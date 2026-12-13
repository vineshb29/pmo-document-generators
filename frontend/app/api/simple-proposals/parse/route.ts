import { NextRequest, NextResponse } from "next/server"
import { getApiTarget } from "@/lib/api-target"

export async function POST(request: NextRequest) {
  try {
    const apiTarget = getApiTarget()
    const formData = await request.formData()

    const response = await fetch(`${apiTarget}/api/simple-proposals/parse`, {
      method: "POST",
      body: formData,
    })

    if (!response.ok) {
      const errorText = await response.text()
      return NextResponse.json({ error: errorText }, { status: response.status })
    }

    return NextResponse.json(await response.json())
  } catch (error) {
    console.error("Proposal parse proxy error:", error)
    return NextResponse.json({ error: "Failed to parse proposal input" }, { status: 500 })
  }
}
