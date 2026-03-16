export const API_BASE = process.env.NEXT_PUBLIC_API_URL || ""

export class ApiError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = "ApiError"
    this.status = status
    this.detail = detail
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { params?: Record<string, string | undefined> } = {}
): Promise<T> {
  const { params, headers: providedHeaders, ...requestInit } = options
  const headers = new Headers(providedHeaders)

  if (!headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json")
  }

  const basePath = `${API_BASE.replace(/\/$/, "")}/api/v1${path}`
  const searchParams = new URLSearchParams()

  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined) {
      searchParams.set(key, value)
    }
  }

  const query = searchParams.toString()
  const url = query ? `${basePath}?${query}` : basePath

  const response = await fetch(url, {
    ...requestInit,
    headers,
  })

  if (!response.ok) {
    let detail = response.statusText || "Request failed"

    try {
      const errorData = (await response.json()) as { detail?: unknown }

      if (typeof errorData.detail === "string") {
        detail = errorData.detail
      } else if (errorData.detail !== undefined) {
        detail = JSON.stringify(errorData.detail)
      }
    } catch {
      try {
        const text = await response.text()

        if (text) {
          detail = text
        }
      } catch {}
    }

    throw new ApiError(response.status, detail)
  }

  return (await response.json()) as T
}
