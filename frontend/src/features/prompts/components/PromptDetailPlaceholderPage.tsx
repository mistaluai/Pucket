import type { MouseEvent as ReactMouseEvent } from 'react'
import type { Project } from '../../projects/api/projectApi'
import { navigate, projectPath } from '../../projects/utils'

function handleLinkClick(event: ReactMouseEvent<HTMLAnchorElement>, href: string) {
  if (
    event.defaultPrevented ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return
  }
  event.preventDefault()
  navigate(href)
}

export function PromptDetailPlaceholderPage({
  projectId,
  promptName,
  project,
}: {
  projectId: string
  promptName: string
  project: Project | null
}) {
  const promptsHref = projectPath(projectId, 'prompts')

  return (
    <div className="shell-page">
      <div className="shell-page__heading projects-page__heading">
        <div>
          <p className="shell-breadcrumb">
            <a href="/projects" onClick={(event) => handleLinkClick(event, '/projects')}>
              Projects
            </a>
            <span>/</span>
            <a
              href={projectPath(projectId, 'overview')}
              onClick={(event) => handleLinkClick(event, projectPath(projectId, 'overview'))}
            >
              {project?.name ?? 'Project'}
            </a>
            <span>/</span>
            <a href={promptsHref} onClick={(event) => handleLinkClick(event, promptsHref)}>
              Prompts
            </a>
            <span>/</span>
            <span translate="no">{promptName}</span>
          </p>
          <h1 translate="no">{promptName}</h1>
          <p className="shell-page__description">
            Prompt detail, version history, and template editing will live here.
          </p>
        </div>
        <a
          href={promptsHref}
          className="secondary-button projects-create-btn"
          onClick={(event) => handleLinkClick(event, promptsHref)}
        >
          Back to prompts
        </a>
      </div>

      <div className="shell-empty-state">
        <h2>Prompt editor coming next</h2>
        <p>
          Navigation and project context for <code translate="no">{promptName}</code> are ready.
          Version history, template editing, and version comparison are scheduled for the next
          implementation task.
        </p>
      </div>
    </div>
  )
}
