"use client"

import { useState } from "react"
import { CloudUpload } from "lucide-react"

import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

type PdfFileUploadProps = {
  id: string
  disabled: boolean
  onFileSelect: (file: File) => void
  onError: (message: string) => void
  formatHint?: string
}

export function PdfFileUpload({
  id,
  disabled,
  onFileSelect,
  onError,
  formatHint = "Supported format: PDF",
}: PdfFileUploadProps) {
  const [isDragging, setIsDragging] = useState(false)

  function selectFiles(files: FileList | null) {
    if (disabled || !files?.length) return
    if (files.length !== 1) {
      onError("Please upload one PDF at a time.")
      return
    }
    const file = files[0]
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      onError("Please upload a PDF file.")
      return
    }
    onFileSelect(file)
  }

  return (
    <div
      className={`relative rounded-xl border p-8 text-center shadow-sm transition-colors focus-within:ring-2 focus-within:ring-primary ${
        isDragging && !disabled
          ? "border-primary bg-primary/10"
          : "border-primary/20 bg-gradient-to-br from-white to-primary/5"
      } ${disabled ? "opacity-60" : ""}`}
      onDragOver={(event) => {
        event.preventDefault()
        event.dataTransfer.dropEffect = disabled ? "none" : "copy"
        if (!disabled) setIsDragging(true)
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setIsDragging(false)
        }
      }}
      onDrop={(event) => {
        event.preventDefault()
        setIsDragging(false)
        selectFiles(event.dataTransfer.files)
      }}
    >
      <Input
        id={id}
        type="file"
        accept=".pdf"
        disabled={disabled}
        onChange={(event) => {
          selectFiles(event.target.files)
          event.target.value = ""
        }}
        className="sr-only"
      />
      <Label
        htmlFor={id}
        className={`flex min-h-52 flex-col items-center justify-center gap-4 rounded-lg ${disabled ? "cursor-not-allowed" : "cursor-pointer"}`}
      >
        <div className="flex h-24 w-24 items-center justify-center rounded-full bg-primary/10 text-primary">
          <CloudUpload className="h-12 w-12" />
        </div>
        <div className="space-y-1">
          <p className="text-base font-medium text-foreground">
            {isDragging && !disabled ? "Drop your PDF here" : <>Drag &amp; drop your file here or <span className="text-primary">browse</span></>}
          </p>
          <p className="text-sm text-muted-foreground">{formatHint}</p>
        </div>
      </Label>
    </div>
  )
}
