import storage from "@/utils/storage"
import { STORAGE_KEY } from "@/utils/constants"

export function rememberCodeLanguage(userId, language) {
  if (!userId || !language) {
    return
  }
  storage.set(STORAGE_KEY.LAST_CODE_LANGUAGE, { userId, language })
}

export function forgetCodeLanguage() {
  storage.remove(STORAGE_KEY.LAST_CODE_LANGUAGE)
}

function getRememberedCodeLanguage(userId) {
  const saved = storage.get(STORAGE_KEY.LAST_CODE_LANGUAGE)
  return saved && userId && saved.userId === userId ? saved.language : null
}

export function pickInitialCodeLanguage(allowedLanguages, profile) {
  const userId = profile && profile.user && profile.user.id
  const candidates = [
    getRememberedCodeLanguage(userId),
    profile && profile.language,
  ]
  const picked = candidates.find(
    (language) => language && allowedLanguages.includes(language),
  )
  return picked || allowedLanguages[0] || "C++"
}
