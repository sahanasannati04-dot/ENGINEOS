import type { ReactNode } from "react";

function inline(text: string): ReactNode[] {
  return text
    .split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g)
    .map((part, index) => {
      if (
        part.startsWith("`") &&
        part.endsWith("`") &&
        part.length > 2
      ) {
        return (
          <code key={index}>
            {part.slice(1, -1)}
          </code>
        );
      }

      if (
        part.startsWith("**") &&
        part.endsWith("**") &&
        part.length > 4
      ) {
        return (
          <strong key={index}>
            {part.slice(2, -2)}
          </strong>
        );
      }

      return part;
    });
}

export default function SafeMarkdown({
  content,
}: {
  content: string;
}) {
  const lines = content
    .replace(/\r\n?/g, "\n")
    .split("\n");

  const blocks: ReactNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    const key = index;

    if (line.trimStart().startsWith("```")) {
      const code: string[] = [];
      index++;

      while (
        index < lines.length &&
        !lines[index].trimStart().startsWith("```")
      ) {
        code.push(lines[index]);
        index++;
      }

      if (index < lines.length) index++;

      blocks.push(
        <pre key={key}>
          <code>{code.join("\n")}</code>
        </pre>,
      );

      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.+)$/);

    if (heading) {
      blocks.push(
        <h3 key={key}>
          {inline(heading[2])}
        </h3>,
      );

      index++;
      continue;
    }

    const unordered = /^\s*[-*+]\s+/;
    const ordered = /^\s*\d+\.\s+/;

    if (
      unordered.test(line) ||
      ordered.test(line)
    ) {
      const numbered = ordered.test(line);
      const pattern = numbered ? ordered : unordered;
      const items: ReactNode[] = [];

      while (
        index < lines.length &&
        pattern.test(lines[index])
      ) {
        items.push(
          <li key={index}>
            {inline(
              lines[index].replace(pattern, ""),
            )}
          </li>,
        );

        index++;
      }

      blocks.push(
        numbered
          ? <ol key={key}>{items}</ol>
          : <ul key={key}>{items}</ul>,
      );

      continue;
    }

    if (line.trim()) {
      blocks.push(
        <p key={key}>{inline(line)}</p>,
      );
    }

    index++;
  }

  return (
    <div className="safe-markdown">
      {blocks}
    </div>
  );
}
