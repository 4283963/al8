import CodeHighlight from './CodeHighlight'

export default function AuditResult({ result, projectId }) {
  if (!result) return null

  const { answer, sources } = result

  return (
    <div className="audit-result">
      <div className="result-header">
        <h3>🔍 审计结果</h3>
      </div>

      <div className="result-answer markdown-body" dangerouslySetInnerHTML={{ __html: answer }} />

      {sources && sources.length > 0 && (
        <div className="result-sources">
          <h4>📎 关联代码片段</h4>
          {sources.map((source, i) => (
            <CodeHighlight
              key={i}
              code={source.content || source.chunk_id}
              language={source.language}
              filePath={source.file_path}
              startLine={source.start_line}
              endLine={source.end_line}
              content={source.content}
              projectId={projectId}
            />
          ))}
        </div>
      )}
    </div>
  )
}
