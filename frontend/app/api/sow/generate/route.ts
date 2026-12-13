import { NextRequest, NextResponse } from 'next/server'
import { getApiTarget } from '@/lib/api-target'

export async function POST(request: NextRequest) {
  try {
    const apiTarget = getApiTarget()
    const body = await request.json()
    
    const response = await fetch(`${apiTarget}/api/sow/generate`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
    })

    if (!response.ok) {
      const errorText = await response.text()
      return NextResponse.json(
        { error: errorText },
        { status: response.status }
      )
    }

    // Get the file as ArrayBuffer
    const arrayBuffer = await response.arrayBuffer()
    
    // Preserve the backend's attachment name, including RFC 5987 encoding.
    const contentDisposition = response.headers.get('content-disposition')
    const contentType = response.headers.get('content-type') || 'application/octet-stream'
    const extension = contentType.includes('wordprocessingml') ? 'docx' : 'pptx'

    // Return the file with appropriate headers
    return new NextResponse(arrayBuffer, {
      status: 200,
      headers: {
        'Content-Type': contentType,
        'Content-Disposition': contentDisposition || `attachment; filename="SOW_generated.${extension}"`,
        'Cache-Control': 'no-store',
      },
    })
  } catch (error) {
    console.error('SOW generate proxy error:', error)
    return NextResponse.json(
      { error: 'Failed to generate SOW' },
      { status: 500 }
    )
  }
}
