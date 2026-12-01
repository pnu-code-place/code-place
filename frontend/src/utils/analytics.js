import { GA4_MEASUREMENT_IDS, GA4_DEBUG_HOSTNAMES } from "@/utils/constants"

let measurementId = null

function gtag() {
  window.dataLayer.push(arguments)
}

// GA4 실행
export function initAnalytics() {
  if (measurementId) {
    return
  }

  const id = GA4_MEASUREMENT_IDS[window.location.hostname]
  if (!id) {
    return
  }
  measurementId = id

  window.dataLayer = window.dataLayer || []
  window.gtag = gtag
  gtag("js", new Date())
  // dev는 DebugView 확인
  const isDebug = GA4_DEBUG_HOSTNAMES.includes(window.location.hostname)
  gtag("config", measurementId, isDebug ? { debug_mode: true } : {})

  const script = document.createElement("script")
  script.async = true
  script.src = `https://www.googletagmanager.com/gtag/js?id=${measurementId}`
  document.head.appendChild(script)
}

// DB의 user_id 전송
export function setAnalyticsUserId(userId) {
  if (!measurementId) {
    return
  }
  gtag("set", { user_id: userId ? String(userId) : null })
}
