export function getContestProblemLabel(order) {
  let label = ""
  for (let number = order; number > 0; number = Math.floor((number - 1) / 26)) {
    label = String.fromCharCode(65 + ((number - 1) % 26)) + label
  }
  return label
}
