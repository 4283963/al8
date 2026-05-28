import { useState, useRef } from 'react'

const SUGGESTED_QUERIES = [
  '是否存在SQL注入漏洞？',
  '代码中有没有硬编码的密钥或密码？',
  '是否存在XSS跨站脚本风险？',
  '有没有路径遍历或命令注入的问题？',
  '是否存在开源协议冲突？',
  '检查是否有不安全的反序列化',
]

export default function UploadPanel({ onUploadSuccess, currentProject }) {
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  const [dragOver, setDragOver] = useState(false)
  const fileInputRef = useRef(null)

  const handleFile = async (file) => {
    if (!file || !file.name.endsWith('.zip')) {
      setError('请上传 .zip 格式的项目文件')
      return
    }
    setError('')
    setUploading(true)
    try {
      const result = await onUploadSuccess(file)
    } catch (err) {
      setError(err.message)
    } finally {
      setUploading(false)
    }
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files[0]
    handleFile(file)
  }

  const handleDragOver = (e) => {
    e.preventDefault()
    setDragOver(true)
  }

  const handleDragLeave = () => {
    setDragOver(false)
  }

  const handleInputChange = (e) => {
    const file = e.target.files[0]
    if (file) handleFile(file)
  }

  return (
    <div className="upload-panel">
      <div className="panel-header">
        <h2>📁 项目上传</h2>
        {currentProject && (
          <span className="project-badge">
            已加载: {currentProject.project_id}
            <span className="chunk-count">{currentProject.chunk_count} 代码块</span>
          </span>
        )}
      </div>

      <div
        className={`drop-zone ${dragOver ? 'drag-over' : ''} ${uploading ? 'uploading' : ''}`}
        onDrop={handleDrop}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onClick={() => fileInputRef.current?.click()}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".zip"
          onChange={handleInputChange}
          style={{ display: 'none' }}
        />
        {uploading ? (
          <div className="upload-progress">
            <div className="spinner" />
            <p>正在解析和向量化代码...</p>
          </div>
        ) : (
          <div className="drop-content">
            <div className="drop-icon">📦</div>
            <p>拖放 ZIP 项目文件到此处</p>
            <p className="drop-hint">或点击选择文件（支持 .zip 格式）</p>
          </div>
        )}
      </div>

      {error && <div className="error-msg">{error}</div>}

      {currentProject && (
        <div className="suggestions">
          <h3>🔍 快速审计</h3>
          <div className="suggestion-chips">
            {SUGGESTED_QUERIES.map((q, i) => (
              <button
                key={i}
                className="suggestion-chip"
                onClick={() => onUploadSuccess(null, q)}
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
