import type React from "react"
import Link from "next/link"
import {
  ArrowRight,
  FileText,
  FileSignature,
  Globe2,
} from "lucide-react"

import { PageShellHeader } from "@/components/page-shell-header"
import { cn } from "@/lib/utils"

type ToolCardProps = {
  disabled?: boolean
  title: string
  href: string
  cta: string
  accent: "blue" | "green" | "navy"
  icon: React.ReactNode
  features: Array<{
    label: string
    icon: React.ReactNode
  }>
}

const accentStyles = {
  blue: {
    text: "text-[#2a6fa8]",
    iconBadge: "bg-[#2a6fa8] text-white shadow-[0_18px_36px_rgba(0,114,206,0.24)]",
    featureBadge: "bg-[#2a6fa8] text-white",
    buttonLabel: "!text-white",
    button: "bg-[#2a6fa8] text-white hover:bg-[#005da8]",
    arrow: "bg-[#0062b6]",
    border: "hover:border-[#2a6fa8]/35",
    glow: "from-[#eaf5ff] via-[#f7fbff] to-transparent",
    line: "border-[#c7dcf1]",
    pattern: "border-[#9dc8ee]",
  },
  green: {
    text: "text-[#3f8f5a]",
    iconBadge: "bg-[#3f8f5a] text-white shadow-[0_18px_36px_rgba(31,157,58,0.22)]",
    featureBadge: "bg-[#3f8f5a] text-white",
    buttonLabel: "!text-[#14852f]",
    button: "bg-white text-[#14852f] ring-1 ring-inset ring-[#3f8f5a] hover:bg-[#f2fbf4]",
    arrow: "bg-[#3f8f5a] text-white",
    border: "hover:border-[#3f8f5a]/35",
    glow: "from-[#eef9f1] via-[#fbfefc] to-transparent",
    line: "border-[#cbded1]",
    pattern: "border-[#acd8b7]",
  },
  navy: {
    text: "text-[#1b2a4a]",
    iconBadge: "bg-[#1b2a4a] text-white shadow-[0_18px_36px_rgba(0,31,69,0.2)]",
    featureBadge: "bg-[#1b2a4a] text-white",
    buttonLabel: "!text-white",
    button: "bg-[#1b2a4a] text-white hover:bg-[#002c62]",
    arrow: "bg-[#2a6fa8]",
    border: "hover:border-[#1b2a4a]/35",
    glow: "from-[#edf3f9] via-[#fbfdff] to-transparent",
    line: "border-[#cbd6e4]",
    pattern: "border-[#b8c7d8]",
  },
}

function ToolCard({ title, href, cta, accent, icon, features, disabled = false }: ToolCardProps) {
  const styles = accentStyles[accent]
  const hasFeatures = features.length > 0

  return (
    <article
      className={cn(
        "group relative overflow-hidden rounded-[24px] border border-[#dde5ef] bg-white px-7 pb-7 pt-9 text-center shadow-[0_22px_52px_rgba(15,31,69,0.08)] transition-all duration-300 hover:-translate-y-1 hover:shadow-[0_30px_70px_rgba(15,31,69,0.13)]",
        hasFeatures
          ? "grid min-h-[660px] grid-rows-[112px_176px_1px_208px_56px]"
          : "grid grid-rows-[96px_64px_56px] gap-6 self-start",
        styles.border,
        disabled && "grayscale opacity-60 hover:translate-y-0 hover:shadow-none"
      )}
    >
      <div
        className={cn(
          "absolute inset-x-0 top-0 h-56 bg-gradient-to-br opacity-95",
          styles.glow
        )}
        aria-hidden="true"
      />
      {accent === "blue" ? (
        <div className="absolute -left-16 top-16 h-48 w-56 rounded-[45%] bg-white/75 blur-sm" aria-hidden="true" />
      ) : (
        <div className="absolute left-9 top-11 h-36 w-[78%] -rotate-[-12deg] rounded-[42%] bg-white/70 blur-sm" aria-hidden="true" />
      )}
      <div className="absolute right-0 top-0 h-28 w-56 overflow-hidden opacity-55" aria-hidden="true">
        {accent === "blue" ? (
          <div className="absolute right-[-24px] top-[-54px] h-40 w-72 rounded-[50%] border border-[#7bbcf5]" />
        ) : (
          <div className="grid grid-cols-5 gap-4 p-9">
            {Array.from({ length: 15 }).map((_, index) => (
              <span key={index} className={cn("size-1 rounded-full border-2", styles.pattern)} />
            ))}
          </div>
        )}
      </div>

      <div className="relative z-10 mx-auto flex size-24 items-center justify-center self-start rounded-full bg-white shadow-[0_14px_30px_rgba(15,23,42,0.12)]">
        <div className={cn("flex size-16 items-center justify-center rounded-full", styles.iconBadge)}>
          {icon}
        </div>
      </div>

      <div className={cn("relative z-10 flex flex-col justify-start", hasFeatures && "pt-4")}>
        <h2 className={cn("flex items-center justify-center text-[1.7rem] font-semibold leading-tight tracking-normal", hasFeatures ? "h-12" : "h-16", styles.text)}>
          {title}
        </h2>
      </div>

      {hasFeatures && <>
      <div className={cn("relative z-10 border-t", styles.line)} aria-hidden="true" />

      <div className="relative z-10 flex items-start pt-7">
        <ul className="mx-auto grid w-full max-w-[300px] gap-3.5 text-left text-[0.95rem] font-semibold text-[#263a59]">
          {features.map((feature) => (
            <li key={feature.label} className="flex items-center gap-4">
              <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-full", styles.featureBadge)}>
                {feature.icon}
              </span>
              <span>{feature.label}</span>
            </li>
          ))}
        </ul>
      </div>
      </>}

      <div className="relative z-10 w-full self-end">
        {disabled ? <button disabled className="flex h-14 w-full cursor-not-allowed items-center justify-center rounded-lg bg-slate-200 text-base font-semibold text-slate-600">Still in progress</button> : <Link
          href={href}
          data-slot="button"
          className={cn(
            "flex h-14 w-full items-center justify-center overflow-hidden rounded-lg text-base font-semibold shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#2a6fa8]/20",
            styles.button
          )}
        >
          <span className={cn("flex min-w-0 flex-1 items-center justify-center whitespace-nowrap px-4", styles.buttonLabel)}>
            {cta}
          </span>
          <span className={cn("flex h-full w-14 shrink-0 items-center justify-center !text-white transition-colors", styles.arrow)}>
            <ArrowRight className="size-6" aria-hidden="true" />
          </span>
        </Link>}
      </div>
    </article>
  )
}

export default function ModulesPage() {
  return (
    <div className="min-h-screen bg-[#f7f9fc] text-[#1b2a4a]">
      <PageShellHeader title="PMO Tools" />

      <main className="mx-auto w-full max-w-[1200px] px-5 py-14 sm:px-8 sm:py-16 lg:px-10">
        <section className="grid gap-8 lg:grid-cols-3">
          <ToolCard
            title="SOW Generator"
            href="/dashboard/modules/sow-generator"
            cta="Open SOW Generator"
            accent="blue"
            icon={<FileSignature className="size-9 stroke-[1.8]" aria-hidden="true" />}
            features={[]}
          />

          <ToolCard
            title="IFA SOW Generator"
            href="/dashboard/modules/ifa-sow-generator"
            cta="Open IFA SOW Generator"
            accent="green"
            icon={<Globe2 className="size-9 stroke-[1.8]" aria-hidden="true" />}
            features={[]}
          />

          <ToolCard
            title="Engagement Letter"
            href="/dashboard/modules/engagement-letter-generator"
            cta="Open Engagement Letter"
            accent="navy"
            icon={<FileText className="size-9 stroke-[1.8]" aria-hidden="true" />}
            features={[]}
          />
        </section>
      </main>
    </div>
  )
}
