import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { FormEvent, MouseEvent as ReactMouseEvent } from 'react'
import { CodeEditor } from '../../../components/ui/CodeEditor'
import { JsonEditor } from '../../../components/ui/JsonEditor'
import { SelectMenu } from '../../../components/ui/SelectMenu'
import type { SelectOption } from '../../../components/ui/SelectMenu'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import type { Project } from '../../projects/api/projectApi'
import { formatDateTime, formatFullDateTime, navigate, projectPath } from '../../projects/utils'
import { promptApi } from '../api/promptApi'
import type {
  PaginationMeta,
  PromptSummary,
  PromptVersionDetail,
  PromptVersionSummary,
} from '../api/promptApi'
import {
  MAX_CHANGE_SUMMARY_LENGTH,
  extractTemplateVariables,
  formatActorType,
  parseAndValidateConfigJson,
  validatePromptTemplate,
} from '../utils'
import { ArchivePromptDialog } from './ArchivePromptDialog'
import { PromptComparePanel } from './PromptComparePanel'
import { PromptLabelBadge } from './PromptLabelBadge'
import { PromptLabelsPanel } from './PromptLabelsPanel'

type DetailTab = 'editor' | 'versions' | 'compare' | 'labels'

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

function readDetailUrlState(): {
  tab: DetailTab
  version: number | null
  base: string | null
  target: string | null
} {
  const params = new URLSearchParams(window.location.search)
  const rawTab = params.get('tab')
  const tab: DetailTab =
    rawTab === 'versions' || rawTab === 'compare' || rawTab === 'labels' ? rawTab : 'editor'

  const rawVersion = Number.parseInt(params.get('version') ?? '', 10)
  const version = Number.isFinite(rawVersion) && rawVersion >= 1 ? rawVersion : null

  return {
    tab,
    version,
    base: params.get('base'),
    target: params.get('target'),
  }
}

function syncDetailUrlState(state: {
  tab: DetailTab
  version: number | null
  base: string | null
  target: string | null
}) {
  const params = new URLSearchParams()
  if (state.tab !== 'editor') params.set('tab', state.tab)
  if (state.version !== null) params.set('version', String(state.version))
  if (state.tab === 'compare') {
    if (state.base) params.set('base', state.base)
    if (state.target) params.set('target', state.target)
  }
  const search = params.toString()
  const nextUrl = `${window.location.pathname}${search ? `?${search}` : ''}`
  if (`${window.location.pathname}${window.location.search}` !== nextUrl) {
    window.history.replaceState({}, '', nextUrl)
  }
}

export function PromptDetailPage({
  projectId,
  promptName,
  project,
}: {
  projectId: string
  promptName: string
  project: Project | null
}) {
  const { logout } = useAuth()
  const initialUrl = useMemo(() => readDetailUrlState(), [])

  const [activeTab, setActiveTab] = useState<DetailTab>(initialUrl.tab)
  const [versionsPage, setVersionsPage] = useState(1)
  const [versions, setVersions] = useState<PromptVersionSummary[]>([])
  const [versionsPagination, setVersionsPagination] = useState<PaginationMeta | null>(null)
  const [promptSummary, setPromptSummary] = useState<PromptSummary | null>(null)
  const [labels, setLabels] = useState<Record<string, number>>({})
  const [isArchived, setIsArchived] = useState(false)

  const [selectedVersionNumber, setSelectedVersionNumber] = useState<number | null>(
    initialUrl.version,
  )
  const [loadedVersion, setLoadedVersion] = useState<PromptVersionDetail | null>(null)
  const [templateDraft, setTemplateDraft] = useState('')
  const [configDraft, setConfigDraft] = useState('{}')
  const [changeSummaryDraft, setChangeSummaryDraft] = useState('')

  const [compareBase, setCompareBase] = useState(initialUrl.base ?? '1')
  const [compareTarget, setCompareTarget] = useState(initialUrl.target ?? 'latest')

  const [isLoading, setIsLoading] = useState(true)
  const [isVersionLoading, setIsVersionLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [refreshTick, setRefreshTick] = useState(0)

  const [fieldErrors, setFieldErrors] = useState<{
    template?: string
    config?: string
    changeSummary?: string
  }>({})
  const [saveError, setSaveError] = useState('')
  const [savedVersionNumber, setSavedVersionNumber] = useState<number | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [pendingVersionSwitch, setPendingVersionSwitch] = useState<number | null>(null)
  const [archiveDialogOpen, setArchiveDialogOpen] = useState(false)

  const templateId = useId()
  const configId = useId()
  const summaryId = useId()
  const editorFormRef = useRef<HTMLFormElement>(null)
  const templateRef = useRef<HTMLTextAreaElement>(null)
  const configRef = useRef<HTMLTextAreaElement>(null)
  const prevKeyRef = useRef(`${projectId}:${promptName}`)

  // Reset state immediately when project or prompt changes.
  useEffect(() => {
    const key = `${projectId}:${promptName}`
    if (prevKeyRef.current !== key) {
      prevKeyRef.current = key
      const urlState = readDetailUrlState()
      setActiveTab(urlState.tab)
      setVersionsPage(1)
      setVersions([])
      setVersionsPagination(null)
      setPromptSummary(null)
      setLabels({})
      setIsArchived(false)
      setSelectedVersionNumber(urlState.version)
      setLoadedVersion(null)
      setTemplateDraft('')
      setConfigDraft('{}')
      setChangeSummaryDraft('')
      setCompareBase(urlState.base ?? '1')
      setCompareTarget(urlState.target ?? 'latest')
      setLoadError(null)
      setSaveError('')
      setSavedVersionNumber(null)
      setFieldErrors({})
      setIsLoading(true)
    }
  }, [projectId, promptName])

  // Load versions list and prompt summary (for labels/archived state).
  useEffect(() => {
    const token = readSessionToken()
    if (!token) {
      setIsLoading(false)
      return
    }

    const controller = new AbortController()
    setIsLoading(true)
    setLoadError(null)

    async function findPromptSummary(authToken: string) {
      const firstPage = await promptApi.list(
        projectId,
        { page: 1, pageSize: 100, includeArchived: true },
        authToken,
        controller.signal,
      )
      let found = firstPage.items.find((item) => item.name === promptName) ?? null
      let currentPage = 2
      while (!found && currentPage <= firstPage.pagination.total_pages) {
        const nextPage = await promptApi.list(
          projectId,
          { page: currentPage, pageSize: 100, includeArchived: true },
          authToken,
          controller.signal,
        )
        found = nextPage.items.find((item) => item.name === promptName) ?? null
        currentPage += 1
      }
      return found
    }

    Promise.all([
      promptApi.listVersions(
        projectId,
        promptName,
        { page: versionsPage, pageSize: 20 },
        token,
        controller.signal,
      ),
      findPromptSummary(token),
    ]).then(
      ([versionsRes, matched]) => {
        setVersions(versionsRes.items)
        setVersionsPagination(versionsRes.pagination)

        setPromptSummary(matched)
        if (matched) {
          setLabels(matched.labels)
          setIsArchived(matched.archived)
        }

        const latestNum = versionsRes.items[0]?.version_number ?? matched?.latest_version ?? 1
        setSelectedVersionNumber((current) => current ?? latestNum)

        if (!initialUrl.base) {
          setCompareBase(String(Math.max(1, latestNum - 1)))
        }

        setIsLoading(false)
      },
      (err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (err instanceof ApiError) {
          if (err.status === 401) {
            logout()
            return
          }
          setLoadError(err.message)
        } else {
          setLoadError('Could not load prompt details. Check your connection and try again.')
        }
        setIsLoading(false)
      },
    )

    return () => controller.abort()
  }, [projectId, promptName, versionsPage, refreshTick, logout, initialUrl.base])

  // Load full version detail when selectedVersionNumber changes.
  useEffect(() => {
    if (selectedVersionNumber === null) return
    const token = readSessionToken()
    if (!token) return

    const controller = new AbortController()
    setIsVersionLoading(true)

    promptApi
      .getVersion(projectId, promptName, selectedVersionNumber, token, controller.signal)
      .then(
        (detail) => {
          setLoadedVersion(detail)
          setTemplateDraft(detail.template ?? '')
          const safeConfig = detail.config ?? {}
          setConfigDraft(
            Object.keys(safeConfig).length > 0
              ? JSON.stringify(safeConfig, null, 2)
              : '{}',
          )
          setChangeSummaryDraft('')
          setFieldErrors({})
          setSaveError('')
          setIsVersionLoading(false)
        },
        (err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return
          if (err instanceof ApiError && err.status === 401) {
            logout()
            return
          }
          setIsVersionLoading(false)
        },
      )

    return () => controller.abort()
  }, [projectId, promptName, selectedVersionNumber, refreshTick, logout])

  const updateUrl = useCallback(
    (
      overrides: Partial<{
        tab: DetailTab
        version: number | null
        base: string | null
        target: string | null
      }>,
    ) => {
      syncDetailUrlState({
        tab: overrides.tab ?? activeTab,
        version: overrides.version !== undefined ? overrides.version : selectedVersionNumber,
        base: overrides.base !== undefined ? overrides.base : compareBase,
        target: overrides.target !== undefined ? overrides.target : compareTarget,
      })
    },
    [activeTab, selectedVersionNumber, compareBase, compareTarget],
  )

  const latestVersionNumber = versions[0]?.version_number ?? promptSummary?.latest_version ?? 1

  const versionSelectOptions = useMemo<SelectOption[]>(() => {
    const labelsByVersion = new Map<number, string[]>()
    for (const [labelName, ver] of Object.entries(labels)) {
      const list = labelsByVersion.get(ver) ?? []
      list.push(labelName)
      labelsByVersion.set(ver, list)
    }

    return versions.map((v) => {
      const tags: string[] = []
      if (v.version_number === latestVersionNumber) tags.push('latest')
      const verLabels = labelsByVersion.get(v.version_number)
      if (verLabels) tags.push(...verLabels.sort())
      return {
        value: String(v.version_number),
        label: tags.length > 0 ? `v${v.version_number} (${tags.join(', ')})` : `v${v.version_number}`,
      }
    })
  }, [versions, labels, latestVersionNumber])

  const detectedVariables = useMemo(
    () => extractTemplateVariables(templateDraft),
    [templateDraft],
  )

  const isDirty = useMemo(() => {
    if (!loadedVersion) return false
    const originalConfig =
      Object.keys(loadedVersion.config).length > 0
        ? JSON.stringify(loadedVersion.config, null, 2)
        : '{}'
    return (
      templateDraft !== loadedVersion.template ||
      configDraft !== originalConfig ||
      changeSummaryDraft.trim().length > 0
    )
  }, [loadedVersion, templateDraft, configDraft, changeSummaryDraft])

  useEffect(() => {
    if (!isDirty) return
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [isDirty])

  // Intercept Cmd/Ctrl+S in the Editor tab to save a new version.
  useEffect(() => {
    if (activeTab !== 'editor') return
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        if (isDirty && !isSaving && !isVersionLoading) {
          editorFormRef.current?.requestSubmit()
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeTab, isDirty, isSaving, isVersionLoading])

  function handleTabChange(nextTab: DetailTab) {
    setActiveTab(nextTab)
    updateUrl({ tab: nextTab })
  }

  function applyVersionSwitch(nextVersion: number) {
    setPendingVersionSwitch(null)
    setSelectedVersionNumber(nextVersion)
    setSavedVersionNumber(null)
    setActiveTab('editor')
    updateUrl({ tab: 'editor', version: nextVersion })
  }

  function handleVersionSelect(nextVersion: number) {
    if (nextVersion === selectedVersionNumber) {
      setActiveTab('editor')
      updateUrl({ tab: 'editor', version: nextVersion })
      return
    }
    if (isDirty) {
      setPendingVersionSwitch(nextVersion)
      setActiveTab('editor')
      return
    }
    applyVersionSwitch(nextVersion)
  }

  function handleFormatConfig() {
    const parsed = parseAndValidateConfigJson(configDraft)
    if (parsed.error) {
      setFieldErrors((prev) => ({ ...prev, config: parsed.error ?? undefined }))
      configRef.current?.focus()
      return
    }
    setConfigDraft(JSON.stringify(parsed.config, null, 2))
    setFieldErrors((prev) => ({ ...prev, config: undefined }))
  }

  function handleResetDraft() {
    if (!loadedVersion) return
    setTemplateDraft(loadedVersion.template)
    setConfigDraft(
      Object.keys(loadedVersion.config).length > 0
        ? JSON.stringify(loadedVersion.config, null, 2)
        : '{}',
    )
    setChangeSummaryDraft('')
    setFieldErrors({})
    setSaveError('')
  }

  async function handleSaveVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSaving) return

    setSaveError('')
    setSavedVersionNumber(null)
    const errors: { template?: string; config?: string; changeSummary?: string } = {}

    const templateError = validatePromptTemplate(templateDraft)
    if (templateError) errors.template = templateError

    const parsedConfig = parseAndValidateConfigJson(configDraft)
    if (parsedConfig.error) errors.config = parsedConfig.error

    if (changeSummaryDraft.length > MAX_CHANGE_SUMMARY_LENGTH) {
      errors.changeSummary = `Change summary must be at most ${MAX_CHANGE_SUMMARY_LENGTH} characters.`
    }

    setFieldErrors(errors)
    if (Object.keys(errors).length > 0) {
      if (errors.template) templateRef.current?.focus()
      else if (errors.config) configRef.current?.focus()
      return
    }

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setIsSaving(true)
    try {
      const trimmedSummary = changeSummaryDraft.trim()
      const created = await promptApi.createVersion(
        projectId,
        promptName,
        {
          template: templateDraft,
          config: parsedConfig.config,
          change_summary: trimmedSummary ? trimmedSummary : null,
        },
        token,
      )
      setSavedVersionNumber(created.version_number)
      setSelectedVersionNumber(created.version_number)
      setChangeSummaryDraft('')
      setRefreshTick((t) => t + 1)
      updateUrl({ version: created.version_number })
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setSaveError(err.message)
      } else {
        setSaveError('Could not save version. Check your connection and try again.')
      }
    } finally {
      setIsSaving(false)
    }
  }

  const promptsHref = projectPath(projectId, 'prompts')
  const projectDisplayName = project?.name ?? 'Project'
  const sortedLabelEntries = Object.entries(labels).sort(([a], [b]) => {
    if (a === 'production') return -1
    if (b === 'production') return 1
    return a.localeCompare(b)
  })
  const lineCount = templateDraft ? templateDraft.split('\n').length : 0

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
              {projectDisplayName}
            </a>
            <span>/</span>
            <a href={promptsHref} onClick={(event) => handleLinkClick(event, promptsHref)}>
              Prompts
            </a>
          </p>
          <div className="prompt-detail-title-row">
            <h1 className="mono-input" translate="no">
              {promptName}
            </h1>
            {latestVersionNumber > 0 && (
              <span className="prompt-version-badge mono-input tabular-nums" translate="no">
                v{latestVersionNumber} latest
              </span>
            )}
            {isArchived && <span className="prompt-archived-badge">Archived</span>}
          </div>
          {sortedLabelEntries.length > 0 && (
            <div className="prompt-detail-labels">
              {sortedLabelEntries.map(([key, ver]) => (
                <PromptLabelBadge key={key} label={key} version={ver} />
              ))}
            </div>
          )}
        </div>

        <div className="prompt-detail-header-actions">
          {!isArchived && !isLoading && !loadError && (
            <button
              type="button"
              className="secondary-button projects-create-btn prompt-archive-header-btn"
              onClick={() => setArchiveDialogOpen(true)}
            >
              Archive prompt
            </button>
          )}
          <a
            href={promptsHref}
            className="secondary-button projects-create-btn"
            onClick={(event) => handleLinkClick(event, promptsHref)}
          >
            Back to prompts
          </a>
        </div>
      </div>

      {isLoading ? (
        <div className="projects-skeleton" aria-busy="true" aria-label="Loading prompt details">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      ) : loadError ? (
        <div className="shell-empty-state" role="alert">
          <h2>Could not load prompt</h2>
          <p>{loadError}</p>
          <div className="prompt-detail-error-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={() => setRefreshTick((t) => t + 1)}
            >
              Retry
            </button>
            <a
              href={promptsHref}
              className="secondary-button projects-create-btn"
              onClick={(event) => handleLinkClick(event, promptsHref)}
            >
              Back to prompts
            </a>
          </div>
        </div>
      ) : (
        <>
          <div className="prompt-detail-tabs" role="tablist" aria-label="Prompt sections">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'editor'}
              className={`prompt-detail-tab${activeTab === 'editor' ? ' is-active' : ''}`}
              onClick={() => handleTabChange('editor')}
            >
              Editor
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'versions'}
              className={`prompt-detail-tab${activeTab === 'versions' ? ' is-active' : ''}`}
              onClick={() => handleTabChange('versions')}
            >
              Versions ({versionsPagination?.total_items ?? versions.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'compare'}
              className={`prompt-detail-tab${activeTab === 'compare' ? ' is-active' : ''}`}
              onClick={() => handleTabChange('compare')}
            >
              Compare
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'labels'}
              className={`prompt-detail-tab${activeTab === 'labels' ? ' is-active' : ''}`}
              onClick={() => handleTabChange('labels')}
            >
              Labels ({sortedLabelEntries.length})
            </button>
          </div>

          {activeTab === 'editor' && (
            <form
              ref={editorFormRef}
              className="prompt-editor"
              onSubmit={handleSaveVersion}
              noValidate
            >
              {pendingVersionSwitch !== null && (
                <div className="prompts-warning-banner prompt-discard-banner" role="alert">
                  <p>
                    You have unsaved draft changes. Discard them and load{' '}
                    <strong translate="no">v{pendingVersionSwitch}</strong>?
                  </p>
                  <div className="prompt-save-banner__actions">
                    <button
                      type="button"
                      className="secondary-button secondary-button--sm"
                      onClick={() => setPendingVersionSwitch(null)}
                    >
                      Keep editing
                    </button>
                    <button
                      type="button"
                      className="danger-button secondary-button--sm"
                      onClick={() => applyVersionSwitch(pendingVersionSwitch)}
                    >
                      Discard &amp; switch
                    </button>
                  </div>
                </div>
              )}
              {savedVersionNumber !== null && (
                <div className="prompt-save-banner" role="status">
                  <span>
                    Saved version <strong translate="no">v{savedVersionNumber}</strong>. Drafts are
                    not promoted automatically.
                  </span>
                  <div className="prompt-save-banner__actions">
                    {savedVersionNumber > 1 && (
                      <button
                        type="button"
                        className="secondary-button secondary-button--sm"
                        onClick={() => {
                          const prev = String(savedVersionNumber - 1)
                          const next = String(savedVersionNumber)
                          setCompareBase(prev)
                          setCompareTarget(next)
                          setActiveTab('compare')
                          updateUrl({ tab: 'compare', base: prev, target: next })
                        }}
                      >
                        Compare with v{savedVersionNumber - 1}
                      </button>
                    )}
                    <button
                      type="button"
                      className="secondary-button secondary-button--sm"
                      onClick={() => handleTabChange('labels')}
                    >
                      Assign label
                    </button>
                  </div>
                </div>
              )}

              {saveError && (
                <p className="form-error" role="alert">
                  {saveError}
                </p>
              )}

              <div className="prompt-editor__topbar">
                <div className="prompt-editor__version-select">
                  {versionSelectOptions.length > 0 && selectedVersionNumber !== null && (
                    <SelectMenu
                      label="Viewing version"
                      value={String(selectedVersionNumber)}
                      options={versionSelectOptions}
                      onChange={(val) => handleVersionSelect(Number(val))}
                    />
                  )}
                  {loadedVersion?.created_at && (
                    <span className="prompt-editor__timestamp">
                      Created {formatDateTime(loadedVersion.created_at)}
                      {loadedVersion.created_by_type
                        ? ` · ${formatActorType(loadedVersion.created_by_type)}`
                        : ''}
                    </span>
                  )}
                </div>

                <div className="prompt-editor__actions">
                  {isDirty && (
                    <button
                      type="button"
                      className="secondary-button projects-create-btn"
                      onClick={handleResetDraft}
                      disabled={isSaving}
                    >
                      Reset
                    </button>
                  )}
                  <button
                    type="submit"
                    className="primary-button projects-create-btn"
                    disabled={!isDirty || isSaving || isVersionLoading}
                    title={isDirty ? 'Save new version (⌘S / Ctrl+S)' : 'No unsaved changes'}
                  >
                    {isSaving
                      ? 'Saving…'
                      : `Save as v${latestVersionNumber + 1}`}
                  </button>
                </div>
              </div>

              <div className="prompt-editor__grid">
                <div className="prompt-editor__main">
                  <div className="field-group">
                    <label htmlFor={templateId}>Prompt template</label>
                    <CodeEditor
                      id={templateId}
                      textareaRef={templateRef}
                      name="prompt-template"
                      rows={16}
                      value={templateDraft}
                      onChange={(nextValue) => {
                        setTemplateDraft(nextValue)
                        if (fieldErrors.template) {
                          setFieldErrors((prev) => ({ ...prev, template: undefined }))
                        }
                      }}
                      placeholder="Write your prompt template with {{variables}}…"
                      invalid={Boolean(fieldErrors.template)}
                      disabled={isSaving || isVersionLoading}
                    />
                    {fieldErrors.template && (
                      <p className="field-error" role="alert">
                        {fieldErrors.template}
                      </p>
                    )}
                  </div>
                  <div className="prompt-editor__footer-meta tabular-nums">
                    <span>
                      {lineCount} {lineCount === 1 ? 'line' : 'lines'} ·{' '}
                      {templateDraft.length.toLocaleString()} chars
                    </span>
                    <span>
                      {isVersionLoading
                        ? 'Loading version…'
                        : isDirty
                          ? 'Unsaved draft changes'
                          : `Synced with v${selectedVersionNumber ?? latestVersionNumber}`}
                    </span>
                  </div>
                </div>

                <aside className="prompt-editor__side" aria-label="Variables and configuration">
                  <div className="prompt-editor__panel">
                    <h2 className="prompt-editor__panel-title">Template variables</h2>
                    {detectedVariables.length === 0 ? (
                      <p className="field-hint">
                        No variables detected. Use <code>{'{{variable}}'}</code> syntax.
                      </p>
                    ) : (
                      <div className="prompt-variables-list">
                        {detectedVariables.map((variable) => (
                          <code key={variable} className="prompt-variable-chip" translate="no">
                            {variable}
                          </code>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="prompt-editor__panel">
                    <div className="field-group">
                      <div className="prompt-editor__panel-header">
                        <label htmlFor={configId}>Configuration JSON</label>
                        <button
                          type="button"
                          className="prompts-clear-inline"
                          onClick={handleFormatConfig}
                          disabled={isSaving || isVersionLoading}
                        >
                          Format
                        </button>
                      </div>
                      <JsonEditor
                        id={configId}
                        textareaRef={configRef}
                        name="prompt-config"
                        ariaLabel="Configuration JSON"
                        rows={7}
                        value={configDraft}
                        onChange={(nextValue) => {
                          setConfigDraft(nextValue)
                          if (fieldErrors.config) {
                            setFieldErrors((prev) => ({ ...prev, config: undefined }))
                          }
                        }}
                        placeholder="{}"
                        invalid={Boolean(fieldErrors.config)}
                        disabled={isSaving || isVersionLoading}
                      />
                      {fieldErrors.config && (
                        <p className="field-error" role="alert">
                          {fieldErrors.config}
                        </p>
                      )}
                    </div>
                  </div>

                  <div className="prompt-editor__panel">
                    <div className="field-group">
                      <label htmlFor={summaryId}>
                        Change summary <span className="optional-label">(optional)</span>
                      </label>
                      <input
                        id={summaryId}
                        name="change-summary"
                        type="text"
                        autoComplete="off"
                        maxLength={MAX_CHANGE_SUMMARY_LENGTH}
                        value={changeSummaryDraft}
                        onChange={(event) => {
                          setChangeSummaryDraft(event.target.value)
                          if (fieldErrors.changeSummary) {
                            setFieldErrors((prev) => ({ ...prev, changeSummary: undefined }))
                          }
                        }}
                        placeholder="Clarify JSON output instructions…"
                        disabled={isSaving || isVersionLoading}
                      />
                      {fieldErrors.changeSummary && (
                        <p className="field-error" role="alert">
                          {fieldErrors.changeSummary}
                        </p>
                      )}
                    </div>
                  </div>
                </aside>
              </div>
            </form>
          )}

          {activeTab === 'versions' && (
            <div className="prompt-versions-tab">
              <div className="prompts-table-scroll">
                <table className="projects-table prompts-table prompt-versions-table">
                  <thead>
                    <tr>
                      <th scope="col">Version</th>
                      <th scope="col">Labels</th>
                      <th scope="col">Change summary</th>
                      <th scope="col">Source</th>
                      <th scope="col">Created</th>
                      <th scope="col" className="projects-table__actions-col">
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {versions.map((ver) => {
                      const verLabels = Object.entries(labels)
                        .filter(([, targetVer]) => targetVer === ver.version_number)
                        .sort(([a], [b]) => a.localeCompare(b))
                      return (
                        <tr key={ver.id}>
                          <td data-label="Version">
                            <div className="prompts-name-cell">
                              <strong className="mono-input tabular-nums" translate="no">
                                v{ver.version_number}
                              </strong>
                              {ver.version_number === latestVersionNumber && (
                                <span className="prompt-archived-badge">Latest</span>
                              )}
                            </div>
                          </td>
                          <td data-label="Labels">
                            {verLabels.length === 0 ? (
                              <span className="prompts-muted">—</span>
                            ) : (
                              <div className="prompt-labels-group">
                                {verLabels.map(([key, v]) => (
                                  <PromptLabelBadge key={key} label={key} version={v} />
                                ))}
                              </div>
                            )}
                          </td>
                          <td data-label="Summary">
                            {ver.change_summary ? (
                              <span
                                className="prompt-version-summary"
                                title={ver.change_summary}
                              >
                                {ver.change_summary}
                              </span>
                            ) : (
                              <span className="prompts-muted">—</span>
                            )}
                          </td>
                          <td data-label="Source">
                            <span className="prompts-muted">
                              {formatActorType(ver.created_by_type)}
                            </span>
                          </td>
                          <td
                            data-label="Created"
                            className="projects-table__date"
                            title={formatFullDateTime(ver.created_at)}
                          >
                            {formatDateTime(ver.created_at)}
                          </td>
                          <td className="projects-table__actions-col">
                            <div className="prompt-version-row-actions">
                              <button
                                type="button"
                                className="secondary-button secondary-button--sm"
                                onClick={() => handleVersionSelect(ver.version_number)}
                              >
                                Load in editor
                              </button>
                              <button
                                type="button"
                                className="secondary-button secondary-button--sm"
                                onClick={() => {
                                  const targetRef = String(ver.version_number)
                                  const baseRef = String(Math.max(1, ver.version_number - 1))
                                  setCompareBase(baseRef)
                                  setCompareTarget(targetRef)
                                  setActiveTab('compare')
                                  updateUrl({ tab: 'compare', base: baseRef, target: targetRef })
                                }}
                              >
                                Compare
                              </button>
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {versionsPagination && versionsPagination.total_pages > 1 && (
                <nav className="prompts-pagination" aria-label="Versions pagination">
                  <div className="prompts-pagination__info tabular-nums">
                    Page {versionsPagination.page} of {versionsPagination.total_pages} ·{' '}
                    {versionsPagination.total_items} versions
                  </div>
                  <div className="prompts-pagination__controls">
                    <button
                      type="button"
                      className="secondary-button secondary-button--sm"
                      disabled={versionsPagination.page <= 1}
                      onClick={() => setVersionsPage(versionsPagination.page - 1)}
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      className="secondary-button secondary-button--sm"
                      disabled={versionsPagination.page >= versionsPagination.total_pages}
                      onClick={() => setVersionsPage(versionsPagination.page + 1)}
                    >
                      Next
                    </button>
                  </div>
                </nav>
              )}
            </div>
          )}

          {activeTab === 'compare' && (
            <PromptComparePanel
              projectId={projectId}
              promptName={promptName}
              versions={versions}
              labels={labels}
              baseRef={compareBase}
              targetRef={compareTarget}
              onBaseChange={(ref) => {
                setCompareBase(ref)
                updateUrl({ base: ref })
              }}
              onTargetChange={(ref) => {
                setCompareTarget(ref)
                updateUrl({ target: ref })
              }}
              onSwapRefs={() => {
                setCompareBase(compareTarget)
                setCompareTarget(compareBase)
                updateUrl({ base: compareTarget, target: compareBase })
              }}
            />
          )}

          {activeTab === 'labels' && (
            <div className="prompt-labels-tab">
              <PromptLabelsPanel
                projectId={projectId}
                promptName={promptName}
                labels={labels}
                versions={versions}
                latestVersion={latestVersionNumber}
                onLabelsChanged={(nextLabels) => setLabels(nextLabels)}
              />
            </div>
          )}
        </>
      )}

      <ArchivePromptDialog
        projectId={projectId}
        prompt={
          archiveDialogOpen
            ? {
                project_id: projectId,
                name: promptName,
                archived: isArchived,
                latest_version: latestVersionNumber,
                labels,
                created_at: promptSummary?.created_at ?? '',
                updated_at: promptSummary?.updated_at ?? '',
              }
            : null
        }
        onClose={() => setArchiveDialogOpen(false)}
        onArchived={() => {
          setIsArchived(true)
          navigate(promptsHref)
        }}
        onManageLabels={() => handleTabChange('labels')}
      />
    </div>
  )
}
