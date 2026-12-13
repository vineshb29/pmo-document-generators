import type React from "react"

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return <main className="min-h-screen bg-[#f7f9fc]">{children}</main>
}
