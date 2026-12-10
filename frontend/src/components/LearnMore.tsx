interface LearnMoreProps {
  problem: string;
  fix: string;
  result: string;
}

export function LearnMore({ problem, fix, result }: LearnMoreProps) {
  return (
    <details className="learn-more">
      <summary>Learn more</summary>
      <div className="body">
        <p>
          <strong>Problem:</strong> {problem}
        </p>
        <p>
          <strong>Fix:</strong> {fix}
        </p>
        <p>
          <strong>Result:</strong> {result}
        </p>
      </div>
    </details>
  );
}