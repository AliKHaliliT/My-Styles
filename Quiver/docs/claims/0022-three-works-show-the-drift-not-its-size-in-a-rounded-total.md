# 0022. Three works show the drift, not its size in a rounded total

Status: Supported
Date: 2026-12-22

## Claim

Three works the pass of 2026-12-22 read in full establish what stands
behind [claim 0009, Half even cancels the drift that half up
accumulates](0009-half-even-cancels-the-drift-that-half-up-accumulates.md),
and none of the three states what that claim measured. The drift of
round up and its absence under round to even are a result of
floating-point arithmetic, shown for one number to which a quantity is
added and taken away again and again. That a rounding error which keeps
one sign accumulates across a sum is shown for a running sum in binary
floating point. The statistical review of rounded data treats continuous
values, for which the mean survives rounding and a tie has no weight.
None of the three gives the drift of a total of decimal amounts each
rounded once, half a unit of the last place for every tie. It must
convince a reader who takes the grid result either for a discovery or
for a restatement of the survey the question cites.

## Evidence

Read evidence, quoted from the works the pass of 2026-12-22 read in
full, with no pin, since no tree produced it.

The survey, in its section Exactly Rounded Operations [goldberg1991],
read in a reprint that carries none of the journal's pages: "Rounding is
straightforward, with the exception of how to round halfway cases; for
example, should 12.5 round to 12 or 13?" and "Which of these methods is
best, round up or round to even? Reiser and Knuth [1975] offer the
following reason for preferring round to even." Its Theorem 5 takes two
floating-point numbers x and y, adds y to x and takes it away again at
every step, each operation exactly rounded by round to even, and
concludes that the sequence stays at x or at its first term. Its example
has three decimal digits, x = 1.00 and y = -.555, and under round up
"each successive value of x_n increases by .01, until x_n = 9.45", while
"Under round to even, x_n is always 1.00. This example suggests that
when using the round up rule, computations can gradually drift upward,
whereas when using round to even the theorem says this cannot happen.
Throughout the rest of this paper, round to even will be used." Its
section Operations says of the standard: "the result must be computed
exactly and then rounded to the nearest floating-point number (using
round to even)."

The paper on stochastic rounding, section III [arar2022], read in its
preprint, adds a constant step N times in single precision and gives the
bias of one stochastic mode at each partial sum as "E(ŝ_k − s_k) =
ε(s_k)(1/2 − θ(s_k))", where ε is the gap between the two floating-point
numbers around the sum and θ the share of it to be rounded away.
"Between two powers of the base, θ remain constant as well as the bias.
Because the bias is constant (and, consequently, its sign too), it
accumulates across iterations." Of its experiment: "SR-up-or-down mode
and RN-binary-32 samples have a bias", and "The maximal amplitude of the
bias for both SR-up-or-down and increases with N because of errors
accumulation." Its round to nearest runs one tie rule, section II:
"IEEE-754 mode RN (round to nearest, ties to even)".

The review of rounded data [schneeweiss2006], read in its discussion
paper, calls itself, p. 2, "to a large extent a review of the
literature". It rounds to the nearest point of a grid and sets the tie
aside, p. 3: "(If X happens to ly exactly in the middle between two
adjacent points of the grid, then X∗ is the larger of the two points)."
For a continuous variable it finds, p. 5, "Hence, the expectations of
the rounded and unrounded data are approximately equal", and of the
rounding error, p. 11, "Globally, over the whole density of X∗, the
expectation of δ equals zero approximately". Its asymmetric rounding is
a matter of intervals and not of ties, p. 31: "A simple example of
asymmetric rounding is a situation where even numbers are preferred and
values (0.75 to 1.25) are rounded to 1 while values (1.25 to 2.75) are
rounded to 2", and "Asymmetric rounding has no implications for the
expected value, but it does have an influence on the variance."

## Threats

- Scope of the absence. That none of the three gives the drift of a
  rounded total is said of three works read whole and of nothing else;
  what the literature at large holds is the conjecture of [claim 0023,
  No work found sizes the tie rule's drift in a rounded
  total](0023-no-work-found-sizes-the-tie-rule-s-drift-in-a-rounded-total.md).
- Edition. [goldberg1991] was read in an edited reprint whose text may
  differ from the journal's and which carries no page of it, so the
  quotes are placed by section; [arar2022] was read in its preprint and
  the published text was not compared; [schneeweiss2006] is a discussion
  paper whose published form, four years later, was not opened and is
  held out of this claim.
- Source of the theorem. The survey states the result of Reiser and
  Knuth and this claim quotes the survey; the paper of 1975 and its
  erratum were not opened, and a reading pass reads them when a person
  brings them.
- Selection. The three are the works a sampled pass could open among
  seven neighbors, not the three nearest by any measure, and the four it
  could not open stand in the conjecture's threats.
