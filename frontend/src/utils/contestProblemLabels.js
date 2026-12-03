export function getContestProblemLabel(index) {
  let label = ""
  for (let number = index + 1; number > 0; number = Math.floor((number - 1) / 26)) {
    label = String.fromCharCode(65 + ((number - 1) % 26)) + label
  }
  return label
}

