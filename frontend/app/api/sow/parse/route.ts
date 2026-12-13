import { NextRequest, NextResponse } from 'next/server'
import { getApiTarget } from '@/lib/api-target'

export async function POST(request: NextRequest) {
  try {
    const apiTarget = getApiTarget()
    const formData = await request.formData()
    
    const response = await fetch(`${apiTarget}/api/sow/parse`, {
      method: 'POST',
      body: formData,
    })

    if (!response.ok) {
      const errorText = await response.text()
      return NextResponse.json(
        { error: errorText },
        { status: response.status }
      )
    }

    const data = await response.json()
    return NextResponse.json(data)
  } catch (error) {
    console.error('SOW parse proxy error:', error)
    return NextResponse.json(
      { error: 'Failed to parse SOW input' },
      { status: 500 }
    )
  }
}
