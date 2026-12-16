// One plain paragraph on how the model starts the season, from the run's own model block
// (odds.json "model"), so the words can't drift from the numbers.

export function aboutModel(m) {
  if (!m) return "";
  const parts = m.seasons.map(s => `${s.season} (${s.hr} in ${s.pa} plate appearances, weight ${s.weight})`);
  return `His home run rate per plate appearance starts from a blend of ${parts.join(" and ")}, plus ` +
    `${m.settings.regression_pa} plate appearances at the league rate (${(m.league_hr_per_pa * 100).toFixed(1)} per 100), for ` +
    `${(m.rate_per_pa * 100).toFixed(1)} home runs per 100 plate appearances, held about as firmly as ${m.rate_strength_pa} plate appearances of evidence, ` +
    `and every game he plays updates it. Playing time blends the same seasons, trimmed to ${Math.round(m.settings.availability * 100)}% ` +
    `because regulars play less the next year on average, for ${Math.round(m.share * 100)}% of games at ${m.pa_per_game.toFixed(1)} plate appearances each. ` +
    `Each simulation draws a rate and a share, then plays out the games left. The settings were picked by a backtest on past seasons.`;
}
