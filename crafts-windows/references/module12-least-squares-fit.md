# Module 12 Least-Squares Fit of the SU(3) Parameters

## Boundary

Module 12 fits the SU(3) parameters to the preferred measured values that Module 11 bound,
using Module 11's sealed observable map and nothing else. It reruns no earlier module,
rebinds nothing and changes no choice. When Module 11 bound no value, Module 12 is not
applicable. When the chosen option has at least as many real parameters as measured values
(d.o.f. $\le 0$), it does not fit and the report says so in one sentence.

Code owners: [`module12_fit.py`](../scripts/module12_fit.py) (model, minimizer, parallel
starts, analysis) and [`module12_producer.py`](../scripts/module12_producer.py) (main's
packet and report section).

## The fit

The method is least squares. The parameters $p$ minimize

$$
\chi^2(p)=\sum_i w_i\,\bigl(T_i(p)-y_i\bigr)^2,\qquad w_i=\frac{1}{\sigma_i^2},
$$

over the measured values $y_i$ (relation `equality`), with $T_i$ the map's theory expression:
a weighted least-squares fit, every value weighted by its inverse variance.
$\sigma_i$ combines every quoted uncertainty component in quadrature; for asymmetric errors
it is the side toward $T_i$. Angles (a phase $\operatorname{atan2}$ of two responses, e.g. $\Delta$, named or an
expression) are compared modulo $2\pi$.
Upper and lower limits stay outside $\chi^2$ and the d.o.f.; after the fit each is checked
against the fitted value. The map carries no correlation between measurements; each value
enters once (Module 10 already removed calculated duplicates).

Parameters: real options fit the $N$ real $a_i$; complex options fit $2N-1$ real numbers with
the first parameter real (the global phase). d.o.f. $=$ measured values $-$ real fit parameters.

Every observable is a Hermitian form $x^\dagger Hx$ of the complex parameter vector, a ratio
of two such forms, or $\operatorname{atan2}$ of two; the model and its analytic gradient are
built once from the map's flavor vectors and Gram matrices. A general response expression is a
function of a few such forms: Module 12 reduces it to the cheapest exact form its structure allows
(a ratio or an $\operatorname{atan2}$ of two real-linear combinations of forms, which use the vectorized
analytic gradients above) and otherwise applies the chain rule through the expression's closed grammar
once per evaluation, each form's gradient $2Hx$ taken from the same product. The structure decides it,
in every mode alike; no observable is differentiated numerically.

Minimization: 10,000 Levenberg–Marquardt starts from seeded random directions (start $k$
uses seed $(20261103,k)$), each scaled so its branching fractions match the data's typical
size. The starts run on the run's worker pool; the result does not depend on the worker
count. The solution is the lowest distinct minimum whose estimate, for every parent of the map's
`branching_bound`, of the predicted branching fractions summed over the mode's channels plus the PDG part stays
at most 1; a minimum that exceeds 1 is excluded (a point estimate at the start's end, no uncertainty, no new
request). If every minimum exceeds, the lowest is kept and the report says so. The solution is polished once more.
The report states each parent's sum and the excluded minima (`branching_bound` in the fit JSON).

## What is reported

1. $\chi^2_{\min}/\mathrm{d.o.f.}$ and the $p$ value $P(\chi^2_{\rm d.o.f.}\ge\chi^2_{\min})$.
2. The best fit and its uniqueness. Minima less than $\Delta\chi^2=0.01$ apart are the same fit:
   every start ending that close to the minimum reaches the best fit, and the distinct minima are
   counted at that resolution. This includes the exact symmetries (overall sign; complex
   conjugation when no measured observable is odd under it) and moves along the flat directions,
   where starts also stop marginally short of the minimum. The report also gives $\Delta\chi^2$ to
   the next distinct minimum above it: a small gap means the data barely prefer the best fit over
   another one. When the branching-fraction bound excludes lower minima, the best fit is the
   selected minimum: a start that ends in an excluded minimum does not reach it, and the next
   minima are those above it.
   Overfitting would show as $\chi^2/\mathrm{d.o.f.}\ll1$, not as several best fits.
3. Flat directions, truthfully: right singular vectors of the residual Jacobian at the
   minimum with singular value below $10^{-8}$ of the largest, every row first brought down to
   at most the median row size (one steep row, such as a ratio whose denominator vanishes at
   the minimum, cannot hide the others). A parameter with a component
   along one is undetermined, and the report names the determined or undetermined ones. The
   combinations themselves are listed when the listing is short (at most 24 terms); otherwise
   the report gives their number and the JSON path of a basis of them.
4. Best-fit parameters with errors from the weighted $(J^{\mathsf T}WJ)^{+}$, $W=\operatorname{diag}(w_i)$,
   on the determined subspace, not rescaled by $\chi^2_{\min}/\mathrm{d.o.f.}$ (the $\sigma_i$ are
   the measured uncertainties); in $\mathrm{GeV}^{d}$ for mass dimension $d$. The layout's
   `parameter_columns` sets the table in one to three side-by-side blocks.
5. The correlation matrix of the fit parameters when it has at most 20 columns (the A4
   width); otherwise only its path in `module12_fit.json` is given.
6. A histogram of the final $\chi^2/\mathrm{d.o.f.}$ of every start (number of starts per
   bin), with the minimum marked. Every word and number in the plot is Times New Roman.
7. A table of every measured observable: for a branching fraction its channel's flavor amplitude
   from the flavor tables without the CKM factor (numerator over denominator for a ratio; a channel
   whose terms carry different CKM factors keeps them; a mixed physical state shows its combination,
   e.g. $\cos\theta_P\,\tfrac{\sqrt2}{4}a_1$), the reported value, the fitted value with its
   propagated error (a fitted value without one is shown at the decimal place of its measured
   error), and the pull $(T_i-y_i)/\sigma_i$. Only this table shows that column. Rows with
   $2\le|\mathrm{pull}|<3$ are blue; rows with $|\mathrm{pull}|\ge3$ or an exceeded limit are red.
8. Main's analysis (below).
9. Predicted values: for every physical channel of the mode (the Module 10 channels, mixed states such as
   $K_S^0$, $K_L^0$, $\eta$, $\eta'$ included), the absolute branching fraction and every sealed Module 8
   angular definition that is not an angle of others: a phase $\operatorname{atan2}$ of two responses (such
   as $\Delta=\operatorname{atan2}(\beta,\gamma)$) is omitted, so a Lee--Yang mode shows $\alpha,\beta,\gamma$.
   A definition that vanishes in every channel of the chosen option, weak phases neglected (for example
   $\beta$ with real parameters), is omitted too; where a kept definition vanishes in one channel it shows $0$.
   No ratio is predicted. Values are taken at the best fit; each error is $\sqrt{g^{\mathsf T}Cg}$ with the
   value's gradient $g$ and the fit covariance $C=(J^{\mathsf T}WJ)^{+}$ on the determined subspace, and a
   value with a component along a flat direction is undetermined. A channel that vanishes in the chosen
   option shows $0$ (its angular parameters are not defined); a parent without a mean life has no branching
   fraction. Module 11 binds them in the map's `predictions` block; one table, grouped by parent, closes
   the fit section.

`run/module12/module12_fit.json` holds every number above, every start's final $\chi^2$,
all distinct minima, the $\chi^2$ breakdown and the `predictions`.

## Main's analysis

`module12_fit_analysis_required` gives main the fit summary, the $\chi^2$ breakdown by
observable family, parent and source, the 15 largest contributions with their measured
and fitted values, any exceeded limit, the flat directions, the uniqueness result, the
$\Delta\chi^2$ of the next three minima, and every
Module 11 option with its parameter count and d.o.f. for real and complex parameters.

Main submits `{"chi2_sources": ..., "suggestions": ...}` in LaTeX prose (mathematics in
`$...$`, no headings or lists):

- `chi2_sources`: where $\chi^2$ comes from: the families, parents, channels and
  measurements that dominate it, tensions between measurements of one channel, and limits
  the fit exceeds. State the flat directions, uniqueness and next minima as given.
- `suggestions`: required when $\chi^2_{\min}/\mathrm{d.o.f.}>5$, otherwise `null`.
  Give reasonable and feasible next steps for this mode, using the listed options
  (first-order SU(3) breaking, loop topologies, complex parameters) only where their
  d.o.f. stays positive, and naming the specific measurements to re-examine. Never propose
  dropping a measurement without a source-based reason.

The code checks only the structure and renders main's text. The fit section, a function of the
layout, follows the SU(3) sections and precedes the references; main lays out the whole report once
after the last module ([report layout](integrated-pipeline.md#report-layout)).
