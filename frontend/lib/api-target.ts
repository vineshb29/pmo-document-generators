const DEVELOPMENT_API_TARGET = "http://127.0.0.1:8000"

export function getApiTarget(): string {
  const configuredTarget =
    process.env.API_PROXY_TARGET || process.env.NEXT_PUBLIC_API_URL

  const target =
    configuredTarget ||
    (process.env.NODE_ENV === "development" ? DEVELOPMENT_API_TARGET : "")

  if (!target) {
    throw new Error(
      "Set API_PROXY_TARGET or NEXT_PUBLIC_API_URL to the deployed backend URL."
    )
  }

  return target.replace(/\/+$/, "")
}
