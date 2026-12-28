import React from 'react';
import { ArrowLeft, ArrowUpRight, Check } from 'lucide-react';
import { topics } from './topicsMeta';
import { Game } from './game';

export const ROADMAP_STAGES = [
  {
    title: 'Stage 1 · Calculation Foundations',
    summary: 'Build fluency with integers, factors, decimals, roots, and powers before tackling word problems.',
    steps: [
      { id: 0, why: 'Start here to master divisibility, remainders, and place-value rules used in every chapter.' },
      { id: 1, why: 'Use number-system factorizations to find common multiples and divisors for fraction and cycle problems.' },
      { id: 2, why: 'Extend whole-number operations to terminating and recurring decimals for fast arithmetic.' },
      { id: 3, why: 'Combine fraction and decimal arithmetic with BODMAS order of operations to simplify expressions cleanly.' },
      { id: 4, why: 'Apply prime factorization and simplification skills to estimate and extract square and cube roots.' },
      { id: 8, why: 'Generalize roots into fractional exponents and surd laws used across algebra and growth formulas.' },
      { id: 9, why: 'Invert exponent rules from Surds and Indices to solve multiplicative and growth-rate equations.' },
    ],
  },
  {
    title: 'Stage 2 · Core Quantitative Reasoning',
    summary: 'Turn arithmetic fluency into proportional thinking, averages, and equation setup.',
    steps: [
      { id: 12, why: 'Use HCF/LCM and fraction simplification to compare quantities proportionally across parts and totals.' },
      { id: 10, why: 'Express ratios out of 100 so you can measure increases, decreases, and shares quickly.' },
      { id: 5, why: 'Combine sum-and-count reasoning with percentage and ratio shifts to analyze group data.' },
      { id: 6, why: 'Translate number-system properties and averages into one- and two-variable linear equations.' },
      { id: 7, why: 'Apply equation setup and ratio differences from earlier steps to track age relationships over time.' },
      { id: 34, why: 'Spot arithmetic, square/cube, and ratio patterns quickly using your number and index foundations.' },
    ],
  },
  {
    title: 'Stage 3 · Commercial & Financial Applications',
    summary: 'Apply ratios and percentages directly to pricing, mixtures, interest, and discounting.',
    steps: [
      { id: 11, why: 'Apply percentage change directly to cost price, selling price, markups, and successive discounts.' },
      { id: 13, why: 'Use ratio and proportion to split business profits by capital invested and time duration.' },
      { id: 20, why: 'Use weighted averages and ratios to blend ingredients, prices, or concentrations.' },
      { id: 21, why: 'Apply percentage rates linearly over time to compute principal, interest, and amount.' },
      { id: 22, why: 'Build on Simple Interest and index laws to model repeated percentage growth on principal.' },
      { id: 28, why: 'Combine ratio shares and percentage yields to compare dividend returns and market values.' },
      { id: 31, why: 'Use simple-interest and percentage-present-worth ideas to separate true discount from face value.' },
      { id: 32, why: 'Compare banker’s gain against True Discount using the same interest-on-face-value formula.' },
    ],
  },
  {
    title: 'Stage 4 · Rates, Work & Motion',
    summary: 'Connect proportional variation and unit rates to work, pipes, speed, trains, and boats.',
    steps: [
      { id: 14, why: 'Connect direct and inverse proportion from Ratio and Proportion to multi-variable rate problems.' },
      { id: 16, why: 'Turn unit-rate fractions and LCM denominators into daily work rates for combined tasks.' },
      { id: 15, why: 'Reuse Time and Work rate-addition methods while accounting for negative outlet rates.' },
      { id: 17, why: 'Apply constant-rate and unit-conversion reasoning to relate speed, distance, and travel time.' },
      { id: 19, why: 'Extend Time and Distance with relative speed and train-length crossing distances.' },
      { id: 18, why: 'Combine relative speed with upstream and downstream current additions from Time and Distance.' },
      { id: 25, why: 'Use relative-speed and ratio comparisons from motion problems to handicap and finish-line races.' },
    ],
  },
  {
    title: 'Stage 5 · Geometry, Counting & Logic',
    summary: 'Move from spatial measurement and clock/calendar cycles to counting and probability.',
    steps: [
      { id: 23, why: 'Use simplification, roots, and ratio scaling to compute 2D perimeters and areas.' },
      { id: 24, why: 'Extend 2D Area formulas into 3D surface areas and volumes using powers and roots.' },
      { id: 33, why: 'Apply right-triangle ratios and surd values from earlier chapters to elevation and depression angles.' },
      { id: 26, why: 'Use modulo remainders from Number System to count odd days across months, years, and leap years.' },
      { id: 27, why: 'Apply relative angular speed—like relative motion—to track minute and hour hand angles.' },
      { id: 29, why: 'Master factorial and selection counting principles before computing likelihoods.' },
      { id: 30, why: 'Divide favorable counts from Permutations and Combinations by total outcomes to find probabilities.' },
    ],
  },
  {
    title: 'Stage 6 · Data Interpretation',
    summary: 'Synthesize averages, ratios, and percentages to read real charts and tables.',
    steps: [
      { id: 35, why: 'Apply averages, ratios, and percentage comparisons to extract insights from structured tables.' },
      { id: 36, why: 'Read bar heights and multi-year differences using the percentage-change skills built earlier.' },
      { id: 37, why: 'Convert central angles and sector percentages using Ratio, Percentage, and Circle basics.' },
      { id: 38, why: 'Track trends, slopes, and growth rates across time using all earlier Data Interpretation skills.' },
    ],
  },
];

export function RoadmapPage() {
  const g = React.useContext(Game);
  const learnCounts = {};
  for (const id of g?.learn_solved || []) {
    const c = Number(id.split('-')[0]);
    learnCounts[c] = (learnCounts[c] || 0) + 1;
  }

  let stepNumber = 0;
  let totalSolved = 0;
  let completedCount = 0;
  let nextStep = null;

  const stages = ROADMAP_STAGES.map((stage) => {
    const items = stage.steps.map((step) => {
      stepNumber += 1;
      const solved = learnCounts[step.id] || 0;
      const total = g?.totals?.[step.id] || 0;
      const pct = total ? Math.round((solved / total) * 100) : 0;
      totalSolved += solved;

      let status = 'Not started';
      if (total > 0 && solved >= total) {
        status = 'Completed';
        completedCount += 1;
      } else if (solved > 0) {
        status = 'In progress';
      }

      const item = {
        ...step,
        number: stepNumber,
        name: topics[step.id][0],
        solved,
        total,
        pct,
        status,
      };
      if (status !== 'Completed' && !nextStep) {
        nextStep = item;
      }
      return item;
    });
    return { ...stage, items };
  });

  const allCompleted = completedCount === stepNumber;

  return (
    <>
      <button type="button" className="back" data-action="go:home">
        <ArrowLeft size={16} strokeWidth={1.75} /> Home
      </button>
      <h1>Aptitude Roadmap</h1>

      <section className="quest">
        <div>
          <small className="num">TEACHER-GUIDED SEQUENCE · {completedCount} OF {stepNumber} COMPLETED</small>
          <h2 style={{ marginTop: 6 }}>
            {allCompleted
              ? 'Roadmap complete!'
              : nextStep
                ? `Next up: Step ${nextStep.number} · ${nextStep.name}`
                : 'Start your roadmap'}
          </h2>
          <p className="sub" style={{ margin: 0 }}>
            {allCompleted
              ? 'You have completed every Learn topic in the recommended sequence. Revisit any lesson or test yourself in Mock Test.'
              : nextStep?.why}
          </p>
        </div>
        {!allCompleted && nextStep && (
          <button
            type="button"
            className="btn primary"
            data-action={`go:learn/${nextStep.id}/0`}
          >
            {totalSolved === 0 ? 'Start roadmap' : 'Continue roadmap'} <ArrowUpRight size={16} strokeWidth={1.75} />
          </button>
        )}
      </section>

      {stages.map((stage) => (
        <section className="sheet" key={stage.title}>
          <h2>{stage.title}</h2>
          <p className="sub">{stage.summary}</p>
          <ol className="roadmap-timeline">
            {stage.items.map((item) => {
              const isRecommended = nextStep && nextStep.id === item.id;
              const statusClass =
                item.status === 'Completed'
                  ? 'status-completed'
                  : item.status === 'In progress'
                    ? 'status-progress'
                    : 'status-new';
              return (
                <li
                  key={item.id}
                  className={`roadmap-step ${statusClass}${isRecommended ? ' is-recommended' : ''}`}
                >
                  <div className="roadmap-marker" aria-hidden="true">
                    {item.status === 'Completed' ? <Check size={16} strokeWidth={2.5} /> : item.number}
                  </div>
                  <div className="roadmap-body">
                    <div className="row spread">
                      <h3 style={{ margin: 0 }}>
                        Step {item.number} · {item.name}
                        {isRecommended && <span className="roadmap-next-tag">Recommended next</span>}
                      </h3>
                      <span className={`roadmap-status ${statusClass}`}>{item.status}</span>
                    </div>
                    <p className="roadmap-why">{item.why}</p>
                    <div className="roadmap-footer">
                      <div className="roadmap-progress-wrap">
                        <span className="sub num">{item.solved} of {item.total} solved · {item.pct}%</span>
                        <progress className="thin-bar" max={item.total || 1} value={item.solved} />
                      </div>
                      <button
                        type="button"
                        className={isRecommended ? 'btn primary btn-pill-sm' : 'btn btn-pill-sm'}
                        data-action={`go:learn/${item.id}/0`}
                      >
                        {item.status === 'Not started' ? 'Start lesson' : 'Open lesson'} <ArrowUpRight size={14} strokeWidth={1.75} />
                      </button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ol>
        </section>
      ))}
    </>
  );
}
