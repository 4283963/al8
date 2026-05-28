import { useState } from 'react'
import './App.css'
import UploadPanel from './components/UploadPanel'
import ChatPanel from './components/ChatPanel'
import AuditResult from './components/AuditResult'
import { uploadProject, getProjectInfo } from './api/client'

export default function App() {
  const [currentProject, setCurrentProject] = useState(null)
  const [auditResult, setAuditResult] = useState(null)

  const handleUpload = async (file, suggestedQuery) => {
    if (suggestedQuery) {
      const event = new CustomEvent('audit-query', { detail: suggestedQuery })
      window.dispatchEvent(event)
      return
    }

    const result = await uploadProject(file)
    const info = await getProjectInfo(result.project_id)
    setCurrentProject(info || { project_id: result.project_id, chunk_count: result.chunk_count })
    setAuditResult(null)
    return result
  }

  return (
    <div className="app">
      <header className="app-header">
        <div className="app-title">
          <span className="app-icon">🛡️</span>
          <h1>代码安全审计助手</h1>
        </div>
        <p className="app-subtitle">上传项目 → AI 分析 → 发现安全漏洞与协议冲突</p>
      </header>

      <main className="app-main">
        <aside className="app-sidebar">
          <UploadPanel
            onUploadSuccess={handleUpload}
            currentProject={currentProject}
          />
        </aside>

        <section className="app-content">
          <ChatPanel projectId={currentProject?.project_id} />
        </section>
      </main>
    </div>
  )
}
