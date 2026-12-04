import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

// Model output is untrusted. react-markdown never renders raw HTML and strips
// unsafe URLs (javascript: and friends), so it is safe to show as is.

const components: Components = {
  // Headings inside a reply stay small: they sit inside a card, not a page.
  h1: ({ children }) => <p className="font-semibold mt-3 mb-1">{children}</p>,
  h2: ({ children }) => <p className="font-semibold mt-3 mb-1">{children}</p>,
  h3: ({ children }) => <p className="font-semibold mt-3 mb-1">{children}</p>,
  h4: ({ children }) => <p className="font-semibold mt-3 mb-1">{children}</p>,
  h5: ({ children }) => <p className="font-semibold mt-3 mb-1">{children}</p>,
  h6: ({ children }) => <p className="font-semibold mt-3 mb-1">{children}</p>,
  // pre-line keeps the single line breaks chat replies rely on.
  p: ({ children }) => (
    <p className="my-2 first:mt-0 last:mb-0 whitespace-pre-line">{children}</p>
  ),
  strong: ({ children }) => (
    <strong className="font-semibold">{children}</strong>
  ),
  ul: ({ children }) => (
    <ul className="my-2 pl-5 list-disc space-y-1 first:mt-0 last:mb-0">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="my-2 pl-5 list-decimal space-y-1 first:mt-0 last:mb-0">
      {children}
    </ol>
  ),
  li: ({ children }) => <li className="whitespace-pre-line">{children}</li>,
  blockquote: ({ children }) => (
    <blockquote className="my-2 border-l-2 border-border pl-3 text-muted-foreground">
      {children}
    </blockquote>
  ),
  a: ({ children, href }) => (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer nofollow"
      className="underline underline-offset-2"
    >
      {children}
    </a>
  ),
  hr: () => <hr className="my-3 border-border" />,
  // Fenced blocks: the <pre> styles the block, and the inner <code> drops the
  // inline-code chip below.
  pre: ({ children }) => (
    <pre className="my-2 first:mt-0 last:mb-0 overflow-x-auto rounded-md border border-border bg-muted/60 px-3 py-2 font-mono text-xs leading-relaxed [&>code]:bg-transparent [&>code]:p-0 [&>code]:text-xs">
      {children}
    </pre>
  ),
  code: ({ children, className }) => (
    <code
      className={`rounded bg-muted px-1 py-0.5 font-mono text-[0.85em] ${className ?? ""}`}
    >
      {children}
    </code>
  ),
  table: ({ children }) => (
    <div className="my-2 overflow-x-auto">
      <table className="w-full border-collapse text-xs">{children}</table>
    </div>
  ),
  th: ({ children }) => (
    <th className="border border-border px-2 py-1 text-left font-semibold">
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td className="border border-border px-2 py-1 align-top">{children}</td>
  ),
};

/** Renders model output or case text written in Markdown, safely. */
export function Markdown({
  text,
  className = "",
}: {
  text: string;
  className?: string;
}) {
  return (
    <div className={`min-w-0 break-words ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
