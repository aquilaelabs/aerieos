// What a person holds stays through news: uniform.mjs's setup and drivers
// (every page kind, every dialog), then its part `held` alone. A suite of
// its own, not one of the design check's three parts.
process.env.AERIE_UNIFORM_PART = 'held';
await import('./uniform.mjs');
