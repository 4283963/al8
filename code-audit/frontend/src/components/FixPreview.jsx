import { useState, useEffect } from 'react'
import CodeHighlight from './CodeHighlight'

const DIFF_INSERT_COLOR = '#2ea043'
const DIFF_DELETE_COLOR = '#f85149'
const DIFF_INSERT_BG = 'rgba(46, 160, 67, 0.15)'
const DIFF_DELETE_BG = 'rgba(248, 81, 73, 0.15)'

function computeDiffLines(original, fixed) {
  const origLines = original.split('\n')
  const fixedLines = fixed.split('\n')
  const maxLines = Math.max(origLines.length, fixedLines.length)
  
  const diffMap = new Map()
  const origSet = new Set(origLines.map(l => l.trim()))
  const fixedSet = new Set(fixedLines.map(l => l.trim()))
  
  for (let i = 0; i < maxLines; i++) {
    const origLine = origLines[i]
    const fixedLine = fixedLines[i]
    
    if (origLine !== undefined && fixedLine !== undefined && origLine === fixedLine) {
      diffMap.set(`orig-${i}`, 'same')
      diffMap.set(`fixed-${i}`, 'same')
    } else {
      if (origLine !== undefined) {
        const trimmed = origLine.trim()
        if (!fixedSet.has(trimmed)) {
          diffMap.set(`orig-${i}`, 'delete')
        }
      }
      if (fixedLine !== undefined) {
        const trimmed = fixedLine.trim()
        if (!origSet.has(trimmed)) {
          diffMap.set(`fixed-${i}`, 'insert')
        }
      }
    }
  }
  
  return diffMap
}

export default function FixPreview({
  projectId,
  source,
  issueDescription,
  onClose,
  onSuccess,
  api,
}) {
  const [loading, setLoading] = useState(false)
  const [applying, setApplying] = useState(false)
  const [rollbackLoading, setRollbackLoading] = useState(false)
  const [fixData, setFixData] = useState(null)
  const [error, setError] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)
  const [applied, setApplied] = useState(false)
  const [diffMap, setDiffMap] = useState(new Map())

  useEffect(() => {
    if (source && issueDescription && projectId) {
      generateFix()
    }
  }, [source, issueDescription, projectId])

  useEffect(() => {
    if (fixData?.original_code && fixData?.fixed_code) {
      setDiffMap(computeDiffLines(fixData.original_code, fixData.fixed_code))
    }
  }, [fixData])

  const generateFix = async () => {
    setLoading(true)
    setError(null)
    setFixData(null)
    try {
      const data = await api.previewFix({
        project_id: projectId,
        rel_path: source.file_path,
        original_code: source.content,
        start_line: source.start_line,
        end_line: source.end_line,
        language: source.language,
        issue_description: issueDescription,
      })
      if (!data.success) {
        throw new Error(data.error || '生成修复方案失败')
      }
      setFixData(data)
    } catch (err) {
      setError(err.message || '生成修复方案失败')
    } finally {
      setLoading(false)
    }
  }

  const applyFix = async () => {
    if (!fixData) return
    setApplying(true)
    setError(null)
    try {
      const result = await api.applyFix({
        project_id: projectId,
        rel_path: source.file_path,
        original_code: fixData.original_code,
        fixed_code: fixData.fixed_code,
        start_line_hint: source.start_line,
      })
      if (!result.success) {
        throw new Error(result.error || '应用修复失败')
      }
      setApplied(true)
      setSuccessMessage(`✅ 修复已应用到本地文件：${source.file_path}`)
      onSuccess?.(result)
    } catch (err) {
      setError(err.message || '应用修复失败')
    } finally {
      setApplying(false)
    }
  }

  const rollbackFix = async () => {
    if (!source) return
    setRollbackLoading(true)
    setError(null)
    try {
      const result = await api.rollbackFix({
        project_id: projectId,
        rel_path: source.file_path,
      })
      if (!result.success) {
        throw new Error(result.error || '回滚失败')
      }
      setApplied(false)
      setSuccessMessage(`↩️ 已回滚：${source.file_path}`)
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (err) {
      setError(err.message || '回滚失败')
    } finally {
      setRollbackLoading(false)
    }
  }

  if (!source) return null

  const renderCodeWithDiff = (code, side, language) => {
    const lines = code.split('\n')
    const startLine = side === 'orig' ? source.start_line : source.start_line
    
    return (
      <div className="code-block diff-code-block">
        <div className="code-header">
          <span className="code-path">
            {side === 'orig' ? '🟥 修复前' : '🟩 修复后'}
          </span>
          <span className="code-lang">{language}</span>
        </div>
        <div className="code-body">
          <div className="line-numbers">
            {lines.map((_, i) => (
              <span key={i} className="line-num">{startLine + i}</span>
            ))}
          </div>
          <pre className="code-content">
            <code className={`language-${language}`}>
              {lines.map((line, i) => {
                const diffType = diffMap.get(`${side}-${i}`)
                let bgColor = 'transparent'
                let prefix = ''
                if (diffType === 'delete') {
                  bgColor = DIFF_DELETE_BG
                  prefix = '- '
                } else if (diffType === 'insert') {
                  bgColor = DIFF_INSERT_BG
                  prefix = '+ '
                }
                return (
                  <div
                    key={i}
                    className="diff-line"
                    style={{
                      backgroundColor: bgColor,
                      color: diffType === 'delete' ? DIFF_DELETE_COLOR :
                             diffType === 'insert' ? DIFF_INSERT_COLOR : undefined,
                    }}
                  >
                    <span className="diff-prefix">{prefix || '  '}</span>
                    <span>{line || ' '}</span>
                  </div>
                )
              })}
            </code>
          </pre>
        </div>
      </div>
    )
  }

  return (
    <div className="fix-modal-overlay" onClick={onClose}>
      <div className="fix-modal" onClick={(e) => e.stopPropagation()}>
        <div className="fix-modal-header">
          <h3>🔧 一键修复</h3>
          <button className="modal-close-btn" onClick={onClose}>×</button>
        </div>

        <div className="fix-modal-body">
          <div className="fix-issue-info">
            <strong>漏洞描述：</strong>
            <p className="issue-desc">{issueDescription}</p>
            <strong>文件：</strong>
            <p className="issue-file">
              {source.file_path} (L{source.start_line}-L{source.end_line})
            </p>
          </div>

          {error && <div className="error-msg">{error}</div>}
          {successMessage && <div className="success-msg">{successMessage}</div>}

          {loading && (
            <div className="loading-indicator">
              <div className="spinner"></div>
              <span>AI 正在生成修复方案...</span>
            </div>
          )}

          {fixData && !loading && (
            <>
              {fixData.validation && (
                <div className={`validation-box ${fixData.validation.valid ? 'valid' : 'invalid'}`}>
                  <strong>{fixData.validation.valid ? '✅ 修复验证通过' : '⚠️ 修复验证警告'}</strong>
                  {fixData.validation.issues.length > 0 && (
                    <ul>
                      {fixData.validation.issues.map((issue, i) => (
                        <li key={i}>{issue}</li>
                      ))}
                    </ul>
                  )}
                  {fixData.validation.suggestions.length > 0 && (
                    <div className="suggestions">
                      <span>💡 建议：</span>
                      <ul>
                        {fixData.validation.suggestions.map((s, i) => (
                          <li key={i}>{s}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              <div className="diff-container">
                {renderCodeWithDiff(fixData.original_code, 'orig', source.language)}
                {renderCodeWithDiff(fixData.fixed_code, 'fixed', source.language)}
              </div>
            </>
          )}
        </div>

        <div className="fix-modal-footer">
          {!applied ? (
            <>
              <button className="btn btn-secondary" onClick={onClose} disabled={applying}>
                取消
              </button>
              <button
                className="btn btn-primary"
                onClick={applyFix}
                disabled={!fixData || applying}
              >
                {applying ? '应用中...' : '✅ 应用修复'}
              </button>
            </>
          ) : (
            <>
              <button
                className="btn btn-secondary"
                onClick={rollbackFix}
                disabled={rollbackLoading}
              >
                {rollbackLoading ? '回滚中...' : '↩️ 回滚'}
              </button>
              <button className="btn btn-primary" onClick={onClose}>
                完成
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
