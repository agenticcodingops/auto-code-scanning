// Fixture: planted Semgrep p/typescript finding (eval of user input).
// Used by tests to prove the semgrep-typescript hook + CI scanner detect issues.

export function runUserCode(): unknown {
  // The p/typescript taint rule needs a recognized browser input source.
  // An arbitrary function parameter does not establish that source in OSS scans.
  const userInput = window.location.hash;
  // Semgrep rule: javascript.lang.security.detect-eval-with-expression
  // eslint rule: no-eval
  return eval(userInput);
}
