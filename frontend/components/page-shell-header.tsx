import type React from "react"

type PageShellHeaderProps = {
  title: string
  subtitle?: string
  actions?: React.ReactNode
}

export function PageShellHeader({ title, subtitle, actions }: PageShellHeaderProps) {
  return (
    <header className="border-b border-[#d9e0ea] bg-white/95 shadow-[0_1px_0_rgba(15,23,42,0.02)] backdrop-blur supports-[backdrop-filter]:bg-white/90">
      <div className="mx-auto flex w-full max-w-[1200px] items-center justify-between gap-4 px-5 py-4 sm:px-8 lg:px-10">
        <div className="flex min-w-0 items-center gap-4 sm:gap-6">
          <img
            src="/assets/company-logo.png"
            alt="Company"
            className="h-11 w-[82px] shrink-0 object-contain sm:h-14 sm:w-[104px]"
          />
          <div className="h-11 w-px shrink-0 bg-[#c6cfdb] sm:h-14" aria-hidden="true" />
          <div className="min-w-0">
            <h1 className="truncate text-xl font-semibold leading-tight tracking-normal text-[#1b2a4a] sm:text-2xl">
              {title}
            </h1>
            {subtitle && <p className="mt-1 hidden text-sm text-[#344766] sm:block">{subtitle}</p>}
          </div>
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-3">{actions}</div> : null}
      </div>
    </header>
  )
}
