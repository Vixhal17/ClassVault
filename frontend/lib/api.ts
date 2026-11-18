const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

let currentAccessToken: string | null = null;

export function setAccessToken(token: string | null) {
  currentAccessToken = token;
}

export function getAccessToken(): string | null {
  return currentAccessToken;
}

interface ValidationErrorItem {
  loc?: (string | number)[];
  msg?: string;
  message?: string;
  type?: string;
}

interface ApiErrorPayload {
  detail?: string | ValidationErrorItem[] | Record<string, unknown>;
  message?: string;
  error?: string;
}

export function formatApiErrorMessage(errData: unknown, status?: number): string {
  if (!errData || typeof errData !== "object") {
    return status ? `Request failed with status ${status}` : "An unexpected error occurred.";
  }

  const payload = errData as ApiErrorPayload;

  // 1. If detail is a non-empty string
  if (typeof payload.detail === "string" && payload.detail.trim()) {
    return payload.detail;
  }

  // 2. If message or error is a non-empty string
  if (typeof payload.message === "string" && payload.message.trim()) {
    return payload.message;
  }
  if (typeof payload.error === "string" && payload.error.trim()) {
    return payload.error;
  }

  // 3. If detail is an array (FastAPI 422 standard format)
  if (Array.isArray(payload.detail) && payload.detail.length > 0) {
    const messages = payload.detail.map((item: unknown) => {
      if (typeof item === "string") return item;
      if (typeof item === "object" && item !== null) {
        const errorItem = item as ValidationErrorItem;
        const loc = Array.isArray(errorItem.loc) ? errorItem.loc : [];
        const fieldLoc = loc[loc.length - 1];
        let msg = errorItem.msg || errorItem.message || JSON.stringify(item);

        if (typeof msg === "string") {
          msg = msg.replace(/^Value error,\s*/i, "");
          if (fieldLoc === "email" && msg.toLowerCase().includes("valid email address")) {
            return "Please enter a valid university email address (e.g. user@university.edu).";
          }
          if (fieldLoc === "password") {
            return `Password: ${msg}`;
          }
          if (fieldLoc && fieldLoc !== "__root__" && fieldLoc !== "body") {
            const formattedField = String(fieldLoc)
              .replace(/_/g, " ")
              .replace(/\b\w/g, (c) => c.toUpperCase());
            return `${formattedField}: ${msg}`;
          }
        }
        return msg;
      }
      return String(item);
    });

    return messages.filter(Boolean).join(" ");
  }

  // 4. If detail is an object
  if (typeof payload.detail === "object" && payload.detail !== null) {
    const detailObj = payload.detail as Record<string, unknown>;
    if (typeof detailObj.msg === "string") return detailObj.msg;
    if (typeof detailObj.message === "string") return detailObj.message;
    try {
      return JSON.stringify(payload.detail);
    } catch {
      // ignore
    }
  }

  return status ? `Request failed with status ${status}` : "An unexpected error occurred.";
}

interface FetchOptions extends RequestInit {
  retryOn401?: boolean;
}

export async function apiFetch<T>(endpoint: string, options: FetchOptions = {}): Promise<T> {
  const { retryOn401 = true, headers = {}, ...rest } = options;

  const requestHeaders = new Headers(headers);
  if (!requestHeaders.has("Content-Type") && !(rest.body instanceof FormData)) {
    requestHeaders.set("Content-Type", "application/json");
  }

  if (currentAccessToken) {
    requestHeaders.set("Authorization", `Bearer ${currentAccessToken}`);
  }

  const res = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...rest,
    headers: requestHeaders,
    credentials: "include", // sends cookies (for refresh_token)
  });

  if (res.status === 401 && retryOn401 && endpoint !== "/auth/login" && endpoint !== "/auth/refresh") {
    // Attempt silent refresh
    try {
      const refreshRes = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });

      if (refreshRes.ok) {
        const data = await refreshRes.json();
        setAccessToken(data.access_token);

        // Retry original request
        requestHeaders.set("Authorization", `Bearer ${data.access_token}`);
        const retryRes = await fetch(`${API_BASE_URL}${endpoint}`, {
          ...rest,
          headers: requestHeaders,
          credentials: "include",
        });

        if (!retryRes.ok) {
          const errData = await retryRes.json().catch(() => ({}));
          throw new Error(formatApiErrorMessage(errData, retryRes.status));
        }
        return retryRes.json();
      } else {
        setAccessToken(null);
      }
    } catch {
      setAccessToken(null);
    }
  }

  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(formatApiErrorMessage(errData, res.status));
  }

  return res.json();
}
