// Synthetic input population only; owner authority still requires real review.
export function historicalPopulation(config) {
  const subjects = config.history_population_subject_ids === undefined ? [config.hr_user] : config.history_population_subject_ids;
  if (!Array.isArray(subjects) || subjects.length < 1 || subjects.length > 100
    || new Set(subjects).size !== subjects.length || subjects[0] !== config.hr_user
    || subjects.some(subject => typeof subject !== "string" || !subject || subject.trim() !== subject || /\s/.test(subject))) {
    throw new Error("HR_HISTORY_INPUT_POPULATION_INVALID");
  }
  return [...subjects];
}

export function attendanceInputDays(config, days) {
  if (config.reconcile_non_workdays !== undefined && typeof config.reconcile_non_workdays !== "boolean") throw new Error("HR_HISTORY_INPUT_DAY_MODE_INVALID");
  return days.filter(day => day.day_kind === "WORKDAY" || config.reconcile_non_workdays === true);
}
