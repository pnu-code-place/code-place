import api from "@oj/api"

// { id, title, description, problemIds: ["표시 번호", ...] }
export const PROBLEM_SETS = []

const PAGE_SIZE = 250

export async function fetchProblemMap() {
  const problemMap = {}
  let offset = 0
  let total = 0
  do {
    const res = await api.getProblemList(offset, PAGE_SIZE, {})
    const { results, total: count } = res.data.data
    results.forEach((problem) => {
      problemMap[problem._id] = problem
    })
    total = count
    offset += PAGE_SIZE
  } while (offset < total)
  return problemMap
}

export function pickProblems(problemSet, problemMap) {
  return problemSet.problemIds.map((id) => problemMap[id]).filter(Boolean)
}
