import { NextRequest, NextResponse } from "next/server"
import { getApiTarget } from "@/lib/api-target"

function parseFilenameFromContentDisposition(contentDisposition: string | null): string {
  const defaultFilename = "Proposal_generated.pptx"

  if (!contentDisposition) {
    return defaultFilename
  }

  if (contentDisposition.includes("filename*=")) {
    const encodedName = contentDisposition.split("filename*=")[1]?.split(";")[0]?.replace(/^utf-8''/i, "")
    return encodedName ? decodeURIComponent(encodedName) : defaultFilename
  }

  if (contentDisposition.includes("filename=")) {
    return contentDisposition.split("filename=")[1]?.split(";")[0]?.replace(/['"]/g, "").trim() || defaultFilename
  }

  return defaultFilename
}

export async function POST(request: NextRequest) {
  try {
    const apiTarget = getApiTarget()
    const body = await request.json()

    const response = await fetch(`${apiTarget}/api/simple-proposals/generate`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    })

    if (!response.ok) {
      const errorText = await response.text()
      return NextResponse.json({ error: errorText }, { status: response.status })
    }

    const arrayBuffer = await response.arrayBuffer()
    const filename = parseFilenameFromContentDisposition(response.headers.get("content-disposition"))

    return new NextResponse(arrayBuffer, {
      status: 200,
      headers: {
        "Content-Type": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "Content-Disposition": `attachment; filename="${filename}"`,
      },
    })
  } catch (error) {
    console.error("Proposal generate proxy error:", error)
    return NextResponse.json({ error: "Failed to generate proposal" }, { status: 500 })
  }
}
