"use client"

import { useCallback, useEffect, useState } from "react"
import Link from "next/link"
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  FileText,
  Loader2,
  Upload,
  FileType2,
  Maximize2,
  Trash2,
  Info,
  Eye,
} from "lucide-react"

import { PageShellHeader } from "@/components/page-shell-header"
import { recordActivity } from "@/lib/activity"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { PdfFileUpload } from "@/components/pdf-file-upload"
import { Label } from "@/components/ui/label"

const steps = [
  { num: 1, label: "Upload", icon: Upload },
  { num: 2, label: "Download", icon: Download },
]

function StepProgress({ currentStep }: { currentStep: 1 | 2 }) {
  return (
    <div className="mx-auto mb-10 flex max-w-xl items-start justify-between">
      {steps.map(({ num, label, icon: Icon }, idx) => (
        <div key={num} className="flex flex-1 items-start">
          <div className="flex min-w-16 flex-col items-center gap-2">
            <div
              className={`flex h-11 w-11 items-center justify-center rounded-full border-2 text-sm font-semibold transition-all ${
                currentStep === num
                  ? "border-[#2a6fa8] bg-[#2a6fa8] text-white shadow-lg shadow-[#2a6fa8]/20"
                  : currentStep > num
                    ? "border-[#3f8f5a] bg-[#eaf8f0] text-[#3f8f5a]"
                    : "border-slate-200 bg-slate-50 text-slate-400"
              }`}
            >
              {currentStep > num ? <CheckCircle2 className="h-5 w-5" /> : num}
            </div>
            <span className={`text-sm font-medium ${
                currentStep === num ? "text-[#2a6fa8]" :
                currentStep > num ? "text-[#3f8f5a]" : "text-slate-400"
            }`}>
              {label}
            </span>
          </div>
          {idx < steps.length - 1 && (
            <div className={`mt-5 h-0.5 flex-1 ${currentStep > num ? "bg-[#3f8f5a]" : "bg-slate-200"}`} />
          )}
        </div>
      ))}
    </div>
  )
}

function PdfPreviewPanel({ file }: { file: File | null }) {
  const [url, setUrl] = useState<string | null>(null)

  useEffect(() => {
    if (file) {
      const u = URL.createObjectURL(file)
      setUrl(u)
      return () => URL.revokeObjectURL(u)
    } else {
      setUrl(null)
    }
  }, [file])

  const displayName = file?.name || "input_ifa_sow.pdf"

  return (
    <Card className="overflow-hidden border-border/70 bg-white shadow-sm">
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-5">
        <div className="flex flex-wrap items-center gap-3">
          <CardTitle className="text-xl font-semibold">PDF Preview</CardTitle>
          {file ? (
            <div className="flex items-center gap-2 text-sm font-medium text-slate-700 bg-slate-100/80 px-3 py-1 rounded-md">
              <CheckCircle2 className="h-4 w-4 text-green-500" />
              <span className="truncate max-w-[200px]">{file.name}</span>
            </div>
          ) : (
            <Info className="h-4 w-4 text-muted-foreground" />
          )}
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="rounded-full shrink-0"
          onClick={() => {
            if (url) window.open(url, '_blank')
          }}
          disabled={!url}
        >
          <Maximize2 className="h-5 w-5 text-muted-foreground" />
        </Button>
      </CardHeader>
      <CardContent>
        <div className={`overflow-hidden rounded-xl ${url ? "bg-slate-900 shadow-xl" : ""}`}>
          {url ? (
            <iframe src={url} className="w-full h-[520px] rounded-xl" title="PDF Preview" />
          ) : (
            <div className="relative flex flex-col items-center justify-center min-h-[520px] rounded-xl border-2 border-dashed border-primary/20 bg-primary/5 text-center">
              <div className="mb-6 flex h-32 w-32 items-center justify-center rounded-full bg-blue-50 shadow-sm relative">
                <FileText className="h-16 w-16 text-primary" strokeWidth={1.5} />
                <div className="absolute -bottom-1 right-1 rounded-md bg-primary px-3 py-1 text-xs font-bold text-white shadow-md">
                  PDF
                </div>
              </div>

              <p className="text-2xl font-bold text-slate-800">No PDF uploaded</p>
              <p className="mt-2 text-sm font-medium text-slate-500">Upload a PDF to preview it here.</p>

              <div className="mt-12 grid w-full max-w-sm grid-cols-2 gap-6 px-4">
                <div className="flex flex-col items-center gap-3">
                  <div className="flex h-12 w-12 items-center justify-center rounded-full bg-white shadow-sm text-primary">
                    <Eye className="h-5 w-5" />
                  </div>
                  <span className="text-xs font-medium text-slate-500">Instant preview</span>
                </div>
                <div className="flex flex-col items-center gap-3">
                  <div className="flex h-12 w-12 items-center justify-center rounded-full bg-white shadow-sm text-primary">
                    <FileText className="h-5 w-5" />
                  </div>
                  <span className="text-xs font-medium text-slate-500">PDF only</span>
                </div>
              </div>
            </div>
          )}
        </div>
        {file && (
          <div className="mx-auto mt-6 flex w-fit items-center gap-3 rounded-full border border-green-200 bg-green-50 px-8 py-3 text-sm font-semibold text-slate-900 shadow-sm">
            <CheckCircle2 className="h-5 w-5 text-green-500" />
            PDF ready to generate
          </div>
        )}
      </CardContent>
    </Card>
  )
}


export default function IFASOWGeneratorPage() {
  const [inputFile, setInputFile] = useState<File | null>(null)
  const [isGenerating, setIsGenerating] = useState(false)
  const [generatedFile, setGeneratedFile] = useState<{ url: string; name: string } | null>(null)
  const [currentStep, setCurrentStep] = useState<1 | 2>(1)
  const [error, setError] = useState<string | null>(null)
  const [nlIsLead, setNlIsLead] = useState(false)

  useEffect(() => {
    return () => {
      if (generatedFile) URL.revokeObjectURL(generatedFile.url)
    }
  }, [generatedFile])

  const handleParseInput = useCallback(async () => {
    if (!inputFile) {
      setError("Please upload a completed IFA registration PDF")
      return
    }
    setIsGenerating(true)
    setError(null)
    setGeneratedFile(null)
    const activity = `IFA SOW - ${inputFile.name}`
    recordActivity(activity, "ifa", "processing")
    try {
      const body = new FormData()
      body.append("input_file", inputFile)
      // Only send when ticked, so a "Lead Firm" answer on the form still applies otherwise.
      if (nlIsLead) body.append("nl_is_lead", "true")
      const response = await fetch("/api/ifa-sow/generate-from-pdf", { method: "POST", body })
      if (!response.ok) {
        const details = await response.json().catch(() => null)
        throw new Error(typeof details?.detail === "string" ? details.detail : "Unable to generate the IFA Word draft.")
      }
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const header = response.headers.get("content-disposition")
      const encoded = header?.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
      let name = header?.match(/filename="?([^";]+)"?/i)?.[1] || "IFA_SOW_generated.docx"
      if (encoded) {
        try { name = decodeURIComponent(encoded.trim()) } catch { /* use plain filename */ }
      }
      setGeneratedFile({ url, name })
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = name
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      setCurrentStep(2)
      recordActivity(name, "ifa", "completed")
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to generate the IFA SOW.")
      recordActivity(activity, "ifa", "failed")
    } finally {
      setIsGenerating(false)
    }
  }, [inputFile, nlIsLead])

  const handleReset = useCallback(() => {
    setInputFile(null)
    setNlIsLead(false)
    if (generatedFile) URL.revokeObjectURL(generatedFile.url)
    setGeneratedFile(null)
    setCurrentStep(1)
    setError(null)
  }, [generatedFile])

  return (
    <div className="min-h-screen bg-[#f7f9fb]">
      <PageShellHeader
        title="IFA SOW Generator"
        actions={
          <Button variant="outline" size="sm" asChild>
            <Link href="/dashboard/modules">
              <ArrowLeft className="mr-2 h-4 w-4" />
              Back to PMO Tools
            </Link>
          </Button>
        }
      />
      <main className="container mx-auto max-w-7xl px-4 py-10 sm:px-6">
        <StepProgress currentStep={currentStep} />
        {error && (
          <Alert variant="destructive" className="mb-6">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {/* Step 1: Upload */}
        {currentStep === 1 && (
          <div className="grid gap-6 lg:grid-cols-[1.05fr_0.95fr]">
            <PdfPreviewPanel file={inputFile} />
            <Card className="border-border/70 bg-white shadow-sm">
              <CardHeader className="space-y-2">
                <CardTitle className="text-xl font-semibold">Select your file</CardTitle>
                <CardDescription>
                  Upload your completed IFA registration PDF to generate and download an editable Word draft.
                </CardDescription>
                <p data-testid="list-hint" className="rounded-lg bg-blue-50 px-3 py-2 text-sm text-slate-600">
                  Tip: in the form&apos;s Clarification of Scope, put each list item on its own line and start it with
                  &quot;-&quot; or a number such as &quot;1)&quot; so bullets and numbering are kept in the Word output. Enter
                  fees only in the Fee in EUR field; they are placed in the Fees section.
                </p>
              </CardHeader>
              <CardContent className="space-y-8">
                <div className="space-y-2">
                  <Button variant="outline" size="sm" asChild>
                    <a href="/api/ifa-sow/intake-form" download>
                      <Download className="mr-2 h-4 w-4" />Download fillable IFA intake PDF
                    </a>
                  </Button>
                  <p className="text-sm text-muted-foreground">
                    Fill out the PDF, save it with your changes, then upload it below.
                  </p>
                </div>
                <PdfFileUpload
                  id="ifa-sow-pdf-upload"
                  disabled={isGenerating}
                  onFileSelect={(file) => { setInputFile(file); setError(null) }}
                  onError={setError}
                />

                <label className="flex items-start gap-3 rounded-lg border border-border/70 px-3 py-3 text-sm">
                  <input
                    type="checkbox"
                    data-testid="nl-is-lead"
                    className="mt-0.5 h-4 w-4 accent-primary"
                    checked={nlIsLead}
                    disabled={isGenerating}
                    onChange={(event) => setNlIsLead(event.target.checked)}
                  />
                  <span>
                    <span className="font-semibold text-slate-800">COMPANY ADVISORY is the Lead Firm</span>
                    <span className="block text-slate-600">
                      Tick when Company leads. The Company office named in the form becomes the Engagement Firm,
                      and Staff Member is listed for the Lead Firm.
                    </span>
                  </span>
                </label>

                <div className="space-y-3">
                  <Label className="text-sm font-semibold">File details</Label>
                  <div className="flex items-center justify-between rounded-xl border bg-white p-4">
                    <div className="flex min-w-0 items-center gap-4">
                      <div className="flex h-12 w-12 items-center justify-center rounded-md border border-red-200 bg-red-50 text-red-500">
                        <FileType2 className="h-6 w-6" />
                      </div>
                      <div className="min-w-0">
                        <p className="truncate font-semibold">{inputFile?.name || "No PDF selected"}</p>
                        <p className="text-sm text-muted-foreground">
                          {inputFile ? `${(inputFile.size / 1024 / 1024).toFixed(1)} MB` : "Choose a completed intake PDF"}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {inputFile && <CheckCircle2 className="h-5 w-5 text-green-500" />}
                      {inputFile && (
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-8 w-8 text-destructive hover:text-destructive hover:bg-destructive/10"
                          onClick={() => setInputFile(null)}
                          disabled={isGenerating}
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      )}
                    </div>
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="rounded-xl bg-muted/60 p-5">
                    <FileText className="mb-3 h-5 w-5 text-primary" />
                    <p className="text-sm text-muted-foreground">File type</p>
                    <p className="font-semibold">PDF only</p>
                  </div>
                  <div className="rounded-xl bg-muted/60 p-5">
                    <Upload className="mb-3 h-5 w-5 text-primary" />
                    <p className="text-sm text-muted-foreground">Output format</p>
                    <p className="font-semibold">Word (.docx)</p>
                  </div>
                </div>

                <Button
                  size="lg"
                  onClick={handleParseInput}
                  disabled={!inputFile || isGenerating}
                  className="h-12 w-full justify-center gap-2"
                >
                  {isGenerating ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Generating Word document...
                    </>
                  ) : (
                    <>
                      Generate & Download Word
                      <Download className="h-4 w-4" />
                    </>
                  )}
                </Button>
              </CardContent>
            </Card>
          </div>
        )}
        {/* Step 2: Download */}
        {currentStep === 2 && generatedFile && (
          <div className="space-y-6">
            <Card className="border-2 border-primary/20">
              <CardHeader>
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-full bg-green-500/10">
                    <CheckCircle2 className="h-6 w-6 text-green-600" />
                  </div>
                  <div>
                    <CardTitle className="text-lg">IFA SOW Ready!</CardTitle>
                    <CardDescription>Your draft download has started. You can download it again below.</CardDescription>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex items-center justify-between rounded-lg border bg-card p-4 transition-all hover:border-primary/50">
                  <div className="flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10">
                      <FileText className="h-5 w-5 text-primary" />
                    </div>
                    <div>
                      <p className="font-medium">IFA SOW Document</p>
                      <p className="text-sm text-muted-foreground">{generatedFile.name}</p>
                    </div>
                  </div>
                  <Button asChild size="sm">
                    <a href={generatedFile.url} download={generatedFile.name}>
                      <Download className="mr-2 h-4 w-4" />
                      Download
                    </a>
                  </Button>
                </div>
              </CardContent>
            </Card>
            <Button variant="outline" size="lg" onClick={handleReset} className="w-full">
              Create Another IFA SOW
            </Button>
          </div>
        )}
      </main>
    </div>
  )
}
