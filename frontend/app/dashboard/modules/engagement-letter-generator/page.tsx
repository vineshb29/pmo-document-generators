"use client"

import { useEffect, useState } from "react"
import { ArrowLeft, Download, FileText, Loader2 } from "lucide-react"
import Link from "next/link"

import { PageShellHeader } from "@/components/page-shell-header"
import { recordActivity } from "@/lib/activity"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { PdfFileUpload } from "@/components/pdf-file-upload"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"

function attachmentName(header: string | null): string {
  const encoded = header?.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try { return decodeURIComponent(encoded.trim()) } catch { /* use plain filename */ }
  }
  return header?.match(/filename="?([^";]+)"?/i)?.[1] || "Engagement_Letter_generated.docx"
}

async function generationError(response: Response): Promise<string> {
  const details = await response.json().catch(() => null)
  if (typeof details?.detail === "string") return details.detail
  if (Array.isArray(details?.detail)) {
    if (details.detail.some((item: { loc?: unknown[] }) => item.loc?.includes("client_status"))) {
      return "Choose New client or Existing client, then try again."
    }
    return "The upload is missing required information. Select the PDF and client type again."
  }
  if (typeof details?.error === "string") return details.error
  if (response.status >= 500) {
    return `The document service is unavailable (HTTP ${response.status}). Check that the backend is running and retry.`
  }
  if (response.status === 404) {
    return "The Engagement Letter service was not found. Restart the frontend and backend to load the updated routes."
  }
  return `Unable to generate the engagement letter (HTTP ${response.status}).`
}

export default function EngagementLetterGeneratorPage() {
  const [file, setFile] = useState<File | null>(null)
  const [clientStatus, setClientStatus] = useState<"new" | "current" | "">("")
  const [clientAddress, setClientAddress] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [download, setDownload] = useState<{ url: string; name: string } | null>(null)

  useEffect(() => () => {
    if (download) URL.revokeObjectURL(download.url)
  }, [download])

  const generate = async () => {
    if (!file) return setError("Select the completed EL registration PDF first.")
    if (!clientStatus) return setError("Choose whether this is a new or existing client.")
    setBusy(true)
    setError("")
    const activity = `Engagement Letter - ${file.name}`
    recordActivity(activity, "el", "processing")
    try {
      const body = new FormData()
      body.append("input_file", file)
      body.append("client_status", clientStatus)
      if (clientAddress.trim()) body.append("client_address", clientAddress.trim())
      const response = await fetch("/api/engagement-letter/generate-from-pdf", { method: "POST", body })
      if (!response.ok) {
        throw new Error(await generationError(response))
      }
      if (!response.headers.get("content-type")?.includes("wordprocessingml.document")) {
        throw new Error("The document service returned an unexpected response instead of a Word file. Check the backend and try again.")
      }
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const name = attachmentName(response.headers.get("content-disposition"))
      setDownload({ url, name })
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = name
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      recordActivity(name, "el", "completed")
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to generate the Engagement Letter.")
      recordActivity(activity, "el", "failed")
    } finally {
      setBusy(false)
    }
  }

  return <div className="min-h-screen bg-background">
    <PageShellHeader title="Engagement Letter Generator" actions={
      <Button variant="outline" size="sm" asChild>
        <Link href="/dashboard/modules"><ArrowLeft className="mr-2 h-4 w-4" />Back to modules</Link>
      </Button>
    } />
    <main className="mx-auto max-w-3xl space-y-6 p-6">
      {error && <p role="alert" className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      {!download && <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="space-y-2">
            <Button variant="outline" size="sm" asChild>
              <a href="/api/engagement-letter/intake-form" download>
                <Download className="mr-2 h-4 w-4" />Download fillable Engagement Letter intake PDF
              </a>
            </Button>
            <p className="text-sm text-muted-foreground">
              Fill out the PDF, save it with your changes, then choose the client type and upload it.
            </p>
          </div>
          <fieldset disabled={busy} className="space-y-3">
            <legend className="sr-only">Client type</legend>
            <div className="flex flex-wrap gap-6">
              <Label className="flex items-center gap-2" htmlFor="el-client-new">
                <input id="el-client-new" type="radio" name="el-client-status" value="new" required
                  checked={clientStatus === "new"} onChange={() => { setClientStatus("new"); setError("") }} />
                New client
              </Label>
              <Label className="flex items-center gap-2" htmlFor="el-client-current">
                <input id="el-client-current" type="radio" name="el-client-status" value="current" required
                  checked={clientStatus === "current"} onChange={() => { setClientStatus("current"); setError("") }} />
                Existing client
              </Label>
            </div>
          </fieldset>
          <Label htmlFor="el-intake">EL registration PDF</Label>
          <PdfFileUpload
            id="el-intake"
            disabled={busy || !clientStatus}
            onFileSelect={(selected) => { setFile(selected); setClientAddress(""); setError("") }}
            onError={setError}
            formatHint={clientStatus ? "Supported format: PDF" : "Choose the client type first, then add the PDF"}
          />
          {file && <p data-testid="el-file-name" className="flex items-center gap-2 text-sm font-medium"><FileText className="h-4 w-4" />{file.name}</p>}
          {file && <div className="space-y-2">
            <Label htmlFor="el-client-address">Client address (optional)</Label>
            <Textarea
              id="el-client-address"
              aria-describedby="el-client-address-help"
              autoComplete="street-address"
              rows={2}
              disabled={busy}
              value={clientAddress}
              onChange={(event) => setClientAddress(event.target.value)}
            />
            <p id="el-client-address-help" className="text-sm text-muted-foreground">
              Fill this in if the PDF has no address. Put the street and house number on the first line and the postcode, city, and country on the second.
            </p>
          </div>}
          <Button onClick={generate} disabled={!file || !clientStatus || busy} className="w-full">
            {busy ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Generating Word document…</> :
              <><Download className="mr-2 h-4 w-4" />Generate &amp; Download Word</>}
          </Button>
        </CardContent>
      </Card>}
      {download && <Card>
        <CardHeader>
          <CardTitle>Engagement letter draft ready</CardTitle>
          <CardDescription>Your download has started. You can download it again below.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="flex items-center gap-2 break-all"><FileText className="h-5 w-5 shrink-0" />{download.name}</p>
          <div className="flex flex-wrap gap-3">
            <Button asChild><a href={download.url} download={download.name}><Download className="mr-2 h-4 w-4" />Download Word</a></Button>
            <Button variant="outline" onClick={() => { setDownload(null); setFile(null); setClientStatus(""); setClientAddress(""); setError("") }}>Create another</Button>
          </div>
        </CardContent>
      </Card>}
    </main>
  </div>
}
