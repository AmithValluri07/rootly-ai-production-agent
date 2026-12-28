
import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  Bell,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDot,
  Clock3,
  Command,
  Cpu,
  ExternalLink,
  FileCode2,
  GitBranch,
  LayoutDashboard,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Siren,
  Terminal,
  Wifi,
  WifiOff,
  X,
  XCircle,
  Zap,
} from 'lucide-react'
import './App.css'

type Incident = {
  incident_id: string
  title: string
  description?: string
  severity: string
  status: string
  created_at?: string
  updated_at?: string
  history?: unknown[]
  investigation?: {
    evidence?: unknown[]
    assessment?: unknown
    failure_reason?: string | null
  }
  failure_reason?: string | null
  patch_proposals?: PatchProposal[]
}

type PatchProposal = {
  proposal_id: string
  incident_id: string
  summary?: string
  root_cause?: string
  confidence?: number
  review_status?: string
  status?: string
  staging_status?: string
  verification_status?: string
  created_at?: string
  reviewed_by?: string
  review_note?: string
  patches?: Array<{
    file_path?: string
    diff?: string
    explanation?: string
    status?: string
  }>
  tests_to_run?: string[]
  limitations?: string[]
  safety?: Record<string, unknown>
  verification_result?: unknown
}

type Simulation = {
  scenario_id: string
  name?: string
  title?: string
  description?: string
  severity?: string
  category?: string
}

type IncidentResponse = {
  total?: number
  incidents?: Incident[]
}

type ProposalResponse = {
  total?: number
  proposals?: PatchProposal[]
}

type SimulationResponse = {
  total?: number
  scenarios?: Simulation[]
}

type ApiState = 'loading' | 'connected' | 'offline'
type NavItem = 'Overview' | 'Incidents' | 'Patch reviews' | 'Reliability'

type DialogState =
  | { kind: 'approve'; proposal: PatchProposal }
  | { kind: 'reject'; proposal: PatchProposal }
  | { kind: 'report'; proposal: PatchProposal }
  | { kind: 'createIncident' }
  | { kind: 'runScenario'; scenario: Simulation }
  | { kind: 'workspace' }
  | { kind: 'pipeline' }
  | { kind: 'safety' }
  | { kind: 'environment' }
  | { kind: 'profile' }
  | { kind: 'notifications' }
  | null

const API = '/api'

const panelStyle: React.CSSProperties = {
  padding: 18,
  border: '1px solid #292d38',
  borderRadius: 9,
  background: '#141720',
}

const fieldStyle: React.CSSProperties = {
  width: '100%',
  padding: '10px 12px',
  border: '1px solid #343a47',
  borderRadius: 6,
  outline: 'none',
  color: '#e8eaf0',
  background: '#10131a',
  fontSize: 12,
}

const primaryButtonStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  gap: 7,
  padding: '9px 13px',
  border: '1px solid #9a5b4a',
  borderRadius: 6,
  color: '#fff',
  background: '#a85f4d',
  fontSize: 11,
  fontWeight: 650,
}

const secondaryButtonStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  gap: 7,
  padding: '9px 13px',
  border: '1px solid #343a47',
  borderRadius: 6,
  color: '#c7cbd4',
  background: '#1b1f29',
  fontSize: 11,
  fontWeight: 600,
}

async function apiRequest<T>(
  path: string,
  method: 'GET' | 'POST' = 'GET',
  body?: unknown,
): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    method,
    headers: {
      Accept: 'application/json',
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  })

  const responseText = await response.text()
  let data: unknown = null

  if (responseText) {
    try {
      data = JSON.parse(responseText)
    } catch {
      data = responseText
    }
  }

  if (!response.ok) {
    const detail =
      typeof data === 'object' && data !== null && 'detail' in data
        ? String((data as { detail: unknown }).detail)
        : typeof data === 'string'
          ? data
          : `Request failed with status ${response.status}`

    throw new Error(detail)
  }

  return data as T
}

function formatDate(value?: string) {
  if (!value) return '—'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function label(value?: string) {
  if (!value) return 'Unknown'

  return value
    .replaceAll('_', ' ')
    .replaceAll('-', ' ')
    .replace(/\b\w/g, (character) => character.toUpperCase())
}

function severityClass(value?: string) {
  const severity = value?.toLowerCase() ?? ''

  if (severity === 'critical') return 'critical'
  if (severity === 'high') return 'high'
  if (severity === 'medium') return 'medium'
  if (severity === 'low') return 'low'

  return 'unknown'
}

function statusClass(value?: string) {
  return value?.toLowerCase().replaceAll(' ', '-').replaceAll('_', '-') ?? 'unknown'
}

function safeString(value: unknown): string {
  if (value === null || value === undefined) return '—'

  if (typeof value === 'string') {
    return decodeEntities(value)
  }

  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value)
  }

  if (Array.isArray(value)) {
    return value.map(safeString).join(' • ')
  }

  return JSON.stringify(value, null, 2)
}

function decodeEntities(value: string): string {
  const entities: Record<string, string> = {
    '&#xA;': '\n',
    '&#xD;': '\r',
    '&#x9;': '\t',
    '&#x20;': ' ',
    '&#x22;': '"',
    '&#x27;': "'",
    '&#x26;': '&',
    '&#x3C;': '<',
    '&#x3E;': '>',
  }

  return value.replace(
    /&#x(?:A|D|9|20|22|27|26|3C|3E);/gi,
    (match) => entities[match] ?? match,
  )
}

function getProposalState(proposal: PatchProposal) {
  return {
    approved: proposal.review_status?.toLowerCase() === 'approved',
    rejected: proposal.review_status?.toLowerCase() === 'rejected',
    staged: proposal.staging_status?.toLowerCase() === 'staged',
    verified: proposal.verification_status?.toLowerCase() === 'passed',
  }
}

function getProposalLabel(proposal: PatchProposal) {
  if (proposal.verification_status?.toLowerCase() === 'passed') {
    return 'Verified'
  }

  if (proposal.staging_status?.toLowerCase() === 'staged') {
    return 'Staged'
  }

  return label(proposal.review_status || proposal.status)
}

function MetricCard({
  label: title,
  value,
  note,
  icon,
  accent,
}: {
  label: string
  value: string
  note: string
  icon: ReactNode
  accent: string
}) {
  return (
    <article className={`metric-card ${accent}`}>
      <div className="metric-top">
        <span>{title}</span>
        <span className="metric-icon">{icon}</span>
      </div>
      <div className="metric-value">{value}</div>
      <div className="metric-note">
        <span className="metric-note-dot" />
        {note}
      </div>
    </article>
  )
}

function PipelineStep({
  icon,
  label: title,
  detail,
  state,
}: {
  icon: ReactNode
  label: string
  detail: string
  state: 'complete' | 'active' | 'idle'
}) {
  return (
    <div className={`pipeline-step ${state}`}>
      <div className="pipeline-icon">{icon}</div>
      <strong>{title}</strong>
      <span>{detail}</span>
    </div>
  )
}

function Dialog({
  title,
  description,
  onClose,
  children,
}: {
  title: string
  description?: string
  onClose: () => void
  children: ReactNode
}) {
  return (
    <div
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1000,
        display: 'grid',
        placeItems: 'center',
        padding: 18,
        background: '#050609bb',
        backdropFilter: 'blur(5px)',
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        style={{
          width: 'min(560px, 100%)',
          maxHeight: '85vh',
          overflowY: 'auto',
          padding: 22,
          border: '1px solid #353a47',
          borderRadius: 12,
          color: '#e8eaf0',
          background: '#151821',
          boxShadow: '0 25px 80px #0009',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
          <div style={{ flex: 1 }}>
            <h2 style={{ margin: 0, fontSize: 17 }}>{title}</h2>
            {description && (
              <p style={{ margin: '7px 0 0', color: '#9299a7', fontSize: 11, lineHeight: 1.6 }}>
                {description}
              </p>
            )}
          </div>
          <button
            type="button"
            className="icon-button"
            onClick={onClose}
            aria-label="Close dialog"
          >
            <X size={18} />
          </button>
        </div>
        <div style={{ marginTop: 20 }}>{children}</div>
      </section>
    </div>
  )
}

function App() {
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [simulations, setSimulations] = useState<Simulation[]>([])
  const [proposals, setProposals] = useState<PatchProposal[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selectedProposalId, setSelectedProposalId] = useState<string | null>(null)

  const [activeNav, setActiveNav] = useState<NavItem>('Overview')
  const [search, setSearch] = useState('')
  const [severityFilter, setSeverityFilter] = useState('all')

  const [apiState, setApiState] = useState<ApiState>('loading')
  const [loading, setLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [dialog, setDialog] = useState<DialogState>(null)
  const [reviewer, setReviewer] = useState('Workspace owner')
  const [reviewNote, setReviewNote] = useState('')
  const [incidentTitle, setIncidentTitle] = useState('')
  const [incidentDescription, setIncidentDescription] = useState('')
  const [incidentSeverity, setIncidentSeverity] = useState('high')
  const [incidentErrorMessage, setIncidentErrorMessage] = useState('')
  const [reportData, setReportData] = useState<unknown>(null)
  const [readNotifications, setReadNotifications] = useState(false)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')

    try {
      const [incidentData, simulationData] = await Promise.all([
        apiRequest<IncidentResponse>('/incidents'),
        apiRequest<SimulationResponse>('/failure-simulations'),
      ])

      const rows = Array.isArray(incidentData.incidents)
        ? incidentData.incidents
        : []

      const scenarioRows = Array.isArray(simulationData.scenarios)
        ? simulationData.scenarios
        : []

      setIncidents(rows)
      setSimulations(scenarioRows)

      setSelectedId((current) =>
        current && rows.some((item) => item.incident_id === current)
          ? current
          : rows[0]?.incident_id ?? null,
      )

      // Load proposals from each incident's dedicated endpoint.
      // This avoids relying on the incident list embedding every proposal.
      const proposalGroups = await Promise.all(
        rows.map(async (incident) => {
          try {
            const data = await apiRequest<ProposalResponse>(
              `/incidents/${encodeURIComponent(incident.incident_id)}/patch-proposals`,
            )

            return (data.proposals ?? []).map((proposal) => ({
              ...proposal,
              incident_id: proposal.incident_id || incident.incident_id,
            }))
          } catch {
            return (incident.patch_proposals ?? []).map((proposal) => ({
              ...proposal,
              incident_id: proposal.incident_id || incident.incident_id,
            }))
          }
        }),
      )

      const combined = proposalGroups.flat()
      setProposals(combined)

      setSelectedProposalId((current) =>
        current && combined.some((proposal) => proposal.proposal_id === current)
          ? current
          : combined[0]?.proposal_id ?? null,
      )

      setApiState('connected')
    } catch (err) {
      setApiState('offline')
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to reach the Rootly API.',
      )
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const selectedIncident = useMemo(
    () => incidents.find((item) => item.incident_id === selectedId) ?? null,
    [incidents, selectedId],
  )

  const selectedIncidentProposals = useMemo(
    () => proposals.filter((proposal) => proposal.incident_id === selectedId),
    [proposals, selectedId],
  )

  const filteredIncidents = useMemo(() => {
    const query = search.trim().toLowerCase()

    return incidents.filter((incident) => {
      const matchesSearch =
        !query ||
        (incident.title ?? '').toLowerCase().includes(query) ||
        (incident.incident_id ?? '').toLowerCase().includes(query)

      const matchesSeverity =
        severityFilter === 'all' ||
        incident.severity?.toLowerCase() === severityFilter

      return matchesSearch && matchesSeverity
    })
  }, [incidents, search, severityFilter])

  const severityCounts = useMemo(() => ({
    critical: incidents.filter((item) => item.severity?.toLowerCase() === 'critical').length,
    high: incidents.filter((item) => item.severity?.toLowerCase() === 'high').length,
    medium: incidents.filter((item) => item.severity?.toLowerCase() === 'medium').length,
    low: incidents.filter((item) => item.severity?.toLowerCase() === 'low').length,
  }), [incidents])

  const pendingReviews = proposals.filter(
    (proposal) =>
      !['approved', 'rejected'].includes(proposal.review_status?.toLowerCase() ?? ''),
  ).length

  const approvedCount = proposals.filter(
    (proposal) => proposal.review_status?.toLowerCase() === 'approved',
  ).length

  const stagedCount = proposals.filter(
    (proposal) => proposal.staging_status?.toLowerCase() === 'staged',
  ).length

  const verifiedCount = proposals.filter(
    (proposal) => proposal.verification_status?.toLowerCase() === 'passed',
  ).length

  const navigate = (item: NavItem) => {
    setActiveNav(item)
    setDialog(null)
    setError('')
  }

  const notify = (message: string) => {
    setNotice(message)
    window.setTimeout(() => {
      setNotice((current) => current === message ? '' : current)
    }, 5000)
  }

  const proposalPath = (proposal: PatchProposal, action: string) =>
    `/incidents/${encodeURIComponent(proposal.incident_id)}/patch-proposals/${encodeURIComponent(proposal.proposal_id)}/${action}`

  const performProposalAction = async (
    action: 'approve' | 'reject' | 'stage' | 'verify',
    proposal: PatchProposal,
    body?: Record<string, unknown>,
  ) => {
    const actionKey = `${action}-${proposal.proposal_id}`
    setActionLoading(actionKey)
    setError('')
    setNotice('')

    try {
      await apiRequest(
        proposalPath(proposal, action),
        'POST',
        body,
      )

      const messages: Record<typeof action, string> = {
        approve: 'Proposal approved. It is now eligible for controlled staging.',
        reject: 'Proposal rejected. The review decision has been recorded.',
        stage: 'Patch staging completed. The original repository remains separate.',
        verify: 'Verification request completed. Check the returned lifecycle status in the refreshed proposal.',
      }

      notify(messages[action])
      setDialog(null)
      setReviewNote('')
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : `Unable to ${action} proposal.`)
    } finally {
      setActionLoading(null)
    }
  }

  const openReport = async (proposal: PatchProposal) => {
    setActionLoading(`report-${proposal.proposal_id}`)
    setError('')
    setReportData(null)

    try {
      const data = await apiRequest(
        proposalPath(proposal, 'report'),
      )
      setReportData(data)
      setDialog({ kind: 'report', proposal })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to retrieve recovery report.')
    } finally {
      setActionLoading(null)
    }
  }

  const runScenario = async (scenario: Simulation) => {
    setActionLoading(`scenario-${scenario.scenario_id}`)
    setError('')
    setNotice('')

    try {
      const result = await apiRequest<{
        orchestration?: { status?: string; message?: string }
        incident?: Incident
        patch_proposal?: PatchProposal
      }>(
        `/recovery-orchestrations/${encodeURIComponent(scenario.scenario_id)}/run`,
        'POST',
      )

      setDialog(null)
      await refresh()

      if (result.incident?.incident_id) {
        setSelectedId(result.incident.incident_id)
        setActiveNav('Incidents')
      }

      if (result.patch_proposal?.proposal_id) {
        setSelectedProposalId(result.patch_proposal.proposal_id)
      }

      notify(
        result.orchestration?.message ||
        'Recovery orchestration completed. Human approval is required before staging.',
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Scenario execution failed.')
    } finally {
      setActionLoading(null)
    }
  }

  const createIncident = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setActionLoading('create-incident')
    setError('')

    try {
      const result = await apiRequest<Incident>(
        '/incidents',
        'POST',
        {
          title: incidentTitle,
          description: incidentDescription,
          severity: incidentSeverity,
          error_message: incidentErrorMessage,
        },
      )

      setDialog(null)
      setIncidentTitle('')
      setIncidentDescription('')
      setIncidentErrorMessage('')

      await refresh()

      if (result.incident_id) {
        setSelectedId(result.incident_id)
        setActiveNav('Incidents')
      }

      notify('Incident submitted successfully.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create incident.')
    } finally {
      setActionLoading(null)
    }
  }

  const assessment = selectedIncident?.investigation?.assessment

  const pageDescription: Record<NavItem, string> = {
    Overview: 'Monitor incidents, investigate failures, and coordinate safe recovery.',
    Incidents: 'Search, filter, and investigate every incident recorded by Rootly.',
    'Patch reviews': 'Review remediation proposals and manage their approval lifecycle.',
    Reliability: 'Run controlled failure scenarios and inspect recovery orchestration.',
  }

  const notifications = [
    ...(apiState === 'offline'
      ? [{ id: 'api', title: 'Backend connection unavailable', detail: 'The FastAPI service could not be reached.' }]
      : []),
    ...(pendingReviews > 0
      ? [{ id: 'reviews', title: `${pendingReviews} proposal(s) awaiting review`, detail: 'Human approval is required before staging.' }]
      : []),
    ...(stagedCount > 0
      ? [{ id: 'staged', title: `${stagedCount} patch(es) staged`, detail: 'Staged patches are ready for verification when eligible.' }]
      : []),
  ]

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">
            <Activity size={21} strokeWidth={2.4} />
          </div>
          <div className="brand-copy">
            <span className="brand-name">rootly<span>.ai</span></span>
            <span className="brand-caption">PRODUCTION AGENT</span>
          </div>
        </div>

        <button
          type="button"
          className="workspace-switcher"
          onClick={() => setDialog({ kind: 'workspace' })}
          aria-label="Open workspace information"
        >
          <span className="workspace-avatar">R</span>
          <span className="workspace-copy">
            <strong>Rootly workspace</strong>
            <span>Personal environment</span>
          </span>
          <ChevronDown size={15} />
        </button>

        <div className="nav-label">WORKSPACE</div>

        <nav className="main-nav">
          <button
            className={activeNav === 'Overview' ? 'nav-item active' : 'nav-item'}
            onClick={() => navigate('Overview')}
          >
            <LayoutDashboard size={17} />
            <span>Overview</span>
          </button>

          <button
            className={activeNav === 'Incidents' ? 'nav-item active' : 'nav-item'}
            onClick={() => navigate('Incidents')}
          >
            <Siren size={17} />
            <span>Incidents</span>
            <span className="nav-count">{incidents.length}</span>
          </button>

          <button
            className={activeNav === 'Patch reviews' ? 'nav-item active' : 'nav-item'}
            onClick={() => navigate('Patch reviews')}
          >
            <FileCode2 size={17} />
            <span>Patch reviews</span>
            {pendingReviews > 0 && (
              <span className="nav-count attention">{pendingReviews}</span>
            )}
          </button>

          <button
            className={activeNav === 'Reliability' ? 'nav-item active' : 'nav-item'}
            onClick={() => navigate('Reliability')}
          >
            <ShieldCheck size={17} />
            <span>Reliability lab</span>
          </button>
        </nav>

        <div className="nav-label nav-label-spaced">SYSTEM</div>

        <div className="system-nav">
          <button
            type="button"
            className="system-nav-item"
            onClick={() => setDialog({ kind: 'pipeline' })}
          >
            <GitBranch size={16} />
            <span>Agent pipeline</span>
            <span className="system-dot" />
          </button>

          <button
            type="button"
            className="system-nav-item"
            onClick={() => setDialog({ kind: 'safety' })}
          >
            <Terminal size={16} />
            <span>Execution safety</span>
            <ChevronRight size={13} />
          </button>
        </div>

        <div className="sidebar-bottom">
          <button
            type="button"
            className="environment-card"
            onClick={() => setDialog({ kind: 'environment' })}
            style={{ width: '100%', textAlign: 'left', cursor: 'pointer' }}
          >
            <span className="environment-head">
              <span className="environment-indicator" />
              <span>ENVIRONMENT</span>
            </span>
            <strong>Local development</strong>
            <span className="environment-url">127.0.0.1:8000</span>
          </button>

          <div className="profile-row">
            <div className="profile-avatar">RA</div>
            <div className="profile-copy">
              <strong>Workspace owner</strong>
              <span>Administrator</span>
            </div>
            <button
              className="icon-button profile-menu"
              aria-label="Profile menu"
              onClick={() => setDialog({ kind: 'profile' })}
            >
              <Command size={16} />
            </button>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Workspace</span>
            <ChevronRight size={14} />
            <strong>{activeNav}</strong>
          </div>

          <div className="topbar-actions">
            <div className={`api-indicator ${apiState}`}>
              {apiState === 'connected' ? (
                <Wifi size={14} />
              ) : apiState === 'offline' ? (
                <WifiOff size={14} />
              ) : (
                <LoaderCircle size={14} className="spin" />
              )}
              <span>
                {apiState === 'connected'
                  ? 'API connected'
                  : apiState === 'offline'
                    ? 'API unavailable'
                    : 'Connecting'}
              </span>
            </div>

            <div className="topbar-divider" />

            <button
              className="icon-button notification-button"
              aria-label="Notifications"
              onClick={() => {
                setReadNotifications(true)
                setDialog({ kind: 'notifications' })
              }}
            >
              <Bell size={17} />
              {notifications.length > 0 && !readNotifications && <span />}
            </button>

            <button
              className="refresh-button"
              onClick={() => void refresh()}
              disabled={loading}
            >
              <RefreshCw size={14} className={loading ? 'spin' : ''} />
              <span>{loading ? 'Refreshing' : 'Refresh'}</span>
            </button>
          </div>
        </header>

        <div className="page-content">
          <section className="page-heading">
            <div>
              <div className="eyebrow">
                <span className="eyebrow-line" />
                AI OPERATIONS CENTER
              </div>
              <h1>{activeNav === 'Overview' ? 'Command center' : activeNav}</h1>
              <p>{pageDescription[activeNav]}</p>
            </div>

            <div className="heading-meta">
              <div className="live-pill">
                <span className="live-pulse" />
                {apiState === 'connected' ? 'LIVE DATA' : 'API STATUS'}
              </div>
              <span className="last-updated">
                {loading ? 'Synchronizing…' : 'Synced from local API'}
              </span>
            </div>
          </section>

          {error && (
            <div className="error-banner">
              <AlertCircle size={17} />
              <div>
                <strong>Operation could not be completed</strong>
                <span>{error}</span>
              </div>
              <button onClick={() => setError('')} aria-label="Dismiss error">
                <X size={15} />
              </button>
            </div>
          )}

          {notice && (
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                padding: '11px 14px',
                marginBottom: 16,
                border: '1px solid #31523f',
                borderRadius: 8,
                color: '#8bd0a8',
                background: '#17271f',
                fontSize: 11,
              }}
            >
              <CheckCircle2 size={16} />
              <span style={{ flex: 1 }}>{notice}</span>
              <button
                type="button"
                onClick={() => setNotice('')}
                aria-label="Dismiss message"
                style={{ border: 0, color: 'inherit', background: 'transparent' }}
              >
                <X size={14} />
              </button>
            </div>
          )}

          {/* OVERVIEW */}
          {activeNav === 'Overview' && (
            <>
              <section className="metric-grid">
                <MetricCard
                  label="Total incidents"
                  value={apiState === 'connected' ? String(incidents.length) : '—'}
                  note="Recorded in backend"
                  icon={<Siren size={18} />}
                  accent="coral"
                />
                <MetricCard
                  label="Pending approvals"
                  value={apiState === 'connected' ? String(pendingReviews) : '—'}
                  note="Awaiting human review"
                  icon={<Clock3 size={18} />}
                  accent="amber"
                />
                <MetricCard
                  label="Staged patches"
                  value={apiState === 'connected' ? String(stagedCount) : '—'}
                  note="Isolated workspaces"
                  icon={<GitBranch size={18} />}
                  accent="blue"
                />
                <MetricCard
                  label="Verified patches"
                  value={apiState === 'connected' ? String(verifiedCount) : '—'}
                  note="Verification passed"
                  icon={<ShieldCheck size={18} />}
                  accent="green"
                />
              </section>

              <div className="content-grid">
                <IncidentList
                  incidents={filteredIncidents.slice(0, 6)}
                  total={filteredIncidents.length}
                  globalTotal={incidents.length}
                  selectedId={selectedId}
                  search={search}
                  severityFilter={severityFilter}
                  severityCounts={severityCounts}
                  onSearch={setSearch}
                  onSeverity={setSeverityFilter}
                  onSelect={(id) => {
                    setSelectedId(id)
                    setActiveNav('Incidents')
                  }}
                  onViewAll={() => navigate('Incidents')}
                  loading={loading}
                  showViewAll
                  compact
                />

                <IncidentDetails
                  incident={selectedIncident}
                  proposals={selectedIncidentProposals}
                  assessment={assessment}
                  onOpenProposal={(proposal) => {
                    setSelectedProposalId(proposal.proposal_id)
                    navigate('Patch reviews')
                  }}
                  proposalLoading={loading}
                />
              </div>

              <div className="lower-grid">
                <section className="panel lifecycle-panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-kicker">REMEDIATION LIFECYCLE</div>
                      <h2>Patch pipeline</h2>
                    </div>
                    <span className="panel-icon-muted">
                      <GitBranch size={17} />
                    </span>
                  </div>

                  <div className="pipeline">
                    <PipelineStep
                      icon={<Zap size={16} />}
                      label="Generated"
                      detail={`${proposals.length} proposals`}
                      state={proposals.length ? 'complete' : 'idle'}
                    />
                    <div className="pipeline-connector" />
                    <PipelineStep
                      icon={<ShieldCheck size={16} />}
                      label="Human review"
                      detail={`${pendingReviews} pending`}
                      state={pendingReviews ? 'active' : proposals.length ? 'complete' : 'idle'}
                    />
                    <div className="pipeline-connector" />
                    <PipelineStep
                      icon={<GitBranch size={16} />}
                      label="Staging"
                      detail={`${stagedCount} staged`}
                      state={stagedCount ? 'complete' : 'idle'}
                    />
                    <div className="pipeline-connector" />
                    <PipelineStep
                      icon={<CheckCircle2 size={16} />}
                      label="Verification"
                      detail={`${verifiedCount} passed`}
                      state={verifiedCount ? 'complete' : 'idle'}
                    />
                  </div>

                  <div className="safety-note">
                    <ShieldCheck size={15} />
                    <span>
                      Patch application remains a separate, human-controlled action.
                    </span>
                  </div>
                </section>

                <ReliabilitySummary
                  simulations={simulations}
                  apiState={apiState}
                  onExplore={() => navigate('Reliability')}
                  onRun={(scenario) => setDialog({ kind: 'runScenario', scenario })}
                />
              </div>
            </>
          )}

          {/* INCIDENTS */}
          {activeNav === 'Incidents' && (
            <>
              <section className="metric-grid">
                <MetricCard
                  label="Total incidents"
                  value={String(incidents.length)}
                  note="All backend records"
                  icon={<Siren size={18} />}
                  accent="coral"
                />
                <MetricCard
                  label="Critical"
                  value={String(severityCounts.critical)}
                  note="Critical severity"
                  icon={<AlertCircle size={18} />}
                  accent="amber"
                />
                <MetricCard
                  label="High severity"
                  value={String(severityCounts.high)}
                  note="High-priority incidents"
                  icon={<AlertTriangle size={18} />}
                  accent="blue"
                />
                <MetricCard
                  label="Matching results"
                  value={String(filteredIncidents.length)}
                  note="Current search and filters"
                  icon={<Search size={18} />}
                  accent="green"
                />
              </section>

              <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 13 }}>
                <button
                  type="button"
                  style={primaryButtonStyle}
                  onClick={() => setDialog({ kind: 'createIncident' })}
                >
                  <Plus size={15} />
                  Create incident
                </button>
              </div>

              <div className="content-grid">
                <IncidentList
                  incidents={filteredIncidents}
                  total={filteredIncidents.length}
                  globalTotal={incidents.length}
                  selectedId={selectedId}
                  search={search}
                  severityFilter={severityFilter}
                  severityCounts={severityCounts}
                  onSearch={setSearch}
                  onSeverity={setSeverityFilter}
                  onSelect={setSelectedId}
                  loading={loading}
                />

                <IncidentDetails
                  incident={selectedIncident}
                  proposals={selectedIncidentProposals}
                  assessment={assessment}
                  onOpenProposal={(proposal) => {
                    setSelectedProposalId(proposal.proposal_id)
                    navigate('Patch reviews')
                  }}
                  proposalLoading={loading}
                />
              </div>
            </>
          )}

          {/* PATCH REVIEWS */}
          {activeNav === 'Patch reviews' && (
            <section className="panel workspace-panel">
              <div className="panel-header">
                <div>
                  <div className="panel-kicker">HUMAN APPROVAL WORKFLOW</div>
                  <h2>Patch review queue</h2>
                </div>
                <span className="panel-icon-muted">
                  <FileCode2 size={18} />
                </span>
              </div>

              <div className="metric-grid">
                <MetricCard
                  label="Pending reviews"
                  value={String(pendingReviews)}
                  note="Awaiting human decision"
                  icon={<Clock3 size={18} />}
                  accent="amber"
                />
                <MetricCard
                  label="Approved"
                  value={String(approvedCount)}
                  note="Human approved"
                  icon={<CheckCircle2 size={18} />}
                  accent="green"
                />
                <MetricCard
                  label="Staged patches"
                  value={String(stagedCount)}
                  note="Isolated workspaces"
                  icon={<GitBranch size={18} />}
                  accent="blue"
                />
                <MetricCard
                  label="Verified patches"
                  value={String(verifiedCount)}
                  note="Verification passed"
                  icon={<ShieldCheck size={18} />}
                  accent="coral"
                />
              </div>

              {proposals.length > 0 ? (
                <div style={{ display: 'grid', gap: 12, padding: '0 18px 18px' }}>
                  {proposals.map((proposal) => {
                    const incident = incidents.find(
                      (item) => item.incident_id === proposal.incident_id,
                    )
                    const state = getProposalState(proposal)
                    const isSelected = selectedProposalId === proposal.proposal_id

                    return (
                      <article
                        key={proposal.proposal_id}
                        style={{
                          padding: 15,
                          border: `1px solid ${isSelected ? '#805144' : '#303541'}`,
                          borderRadius: 8,
                          background: isSelected ? '#211d20' : '#191c25',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
                          <span className="proposal-mini-icon">
                            <FileCode2 size={17} />
                          </span>

                          <div style={{ flex: 1, minWidth: 0 }}>
                            <strong style={{ display: 'block', color: '#e2e4ea', fontSize: 12 }}>
                              {proposal.summary || 'Patch proposal'}
                            </strong>
                            <div style={{ marginTop: 6, color: '#89909d', fontSize: 10 }}>
                              Incident: {incident?.title || proposal.incident_id}
                            </div>
                            <div style={{ marginTop: 5, color: '#727a89', fontSize: 9 }}>
                              Proposal ID: {proposal.proposal_id}
                            </div>
                          </div>

                          <span className={`status-pill ${statusClass(getProposalLabel(proposal))}`}>
                            {getProposalLabel(proposal)}
                          </span>
                        </div>

                        {proposal.root_cause && (
                          <p style={{ margin: '12px 0', color: '#a7acb7', fontSize: 10, lineHeight: 1.65 }}>
                            <strong style={{ color: '#d6d9e0' }}>Root cause: </strong>
                            {proposal.root_cause}
                          </p>
                        )}

                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 7, marginTop: 12 }}>
                          <button
                            type="button"
                            style={secondaryButtonStyle}
                            onClick={() => setSelectedProposalId(isSelected ? null : proposal.proposal_id)}
                          >
                            {isSelected ? 'Hide details' : 'View details'}
                          </button>

                          {!state.approved && !state.rejected && (
                            <>
                              <button
                                type="button"
                                style={primaryButtonStyle}
                                onClick={() => {
                                  setReviewNote('')
                                  setDialog({ kind: 'approve', proposal })
                                }}
                                disabled={!!actionLoading}
                              >
                                <Check size={14} />
                                Approve
                              </button>
                              <button
                                type="button"
                                style={secondaryButtonStyle}
                                onClick={() => {
                                  setReviewNote('')
                                  setDialog({ kind: 'reject', proposal })
                                }}
                                disabled={!!actionLoading}
                              >
                                <XCircle size={14} />
                                Reject
                              </button>
                            </>
                          )}

                          {state.approved && !state.staged && (
                            <button
                              type="button"
                              style={primaryButtonStyle}
                              onClick={() => void performProposalAction('stage', proposal)}
                              disabled={!!actionLoading}
                            >
                              {actionLoading === `stage-${proposal.proposal_id}`
                                ? <LoaderCircle size={14} className="spin" />
                                : <GitBranch size={14} />}
                              Stage patch
                            </button>
                          )}

                          {state.approved && state.staged && !state.verified && (
                            <button
                              type="button"
                              style={primaryButtonStyle}
                              onClick={() => void performProposalAction('verify', proposal)}
                              disabled={!!actionLoading}
                            >
                              {actionLoading === `verify-${proposal.proposal_id}`
                                ? <LoaderCircle size={14} className="spin" />
                                : <ShieldCheck size={14} />}
                              Run verification
                            </button>
                          )}

                          <button
                            type="button"
                            style={secondaryButtonStyle}
                            onClick={() => void openReport(proposal)}
                            disabled={actionLoading === `report-${proposal.proposal_id}`}
                          >
                            {actionLoading === `report-${proposal.proposal_id}`
                              ? <LoaderCircle size={14} className="spin" />
                              : <ExternalLink size={14} />}
                            Recovery report
                          </button>
                        </div>

                        {isSelected && (
                          <ProposalDetails proposal={proposal} />
                        )}

                        <div style={{ marginTop: 12, color: '#747c89', fontSize: 9 }}>
                          {proposal.patches?.length ?? 0} patch file(s)
                          {' · '}
                          {proposal.tests_to_run?.length ?? 0} test command(s) listed
                          {' · '}
                          Confidence: {typeof proposal.confidence === 'number'
                            ? `${Math.round(proposal.confidence * 100)}%`
                            : 'Not supplied'}
                        </div>
                      </article>
                    )
                  })}
                </div>
              ) : (
                <div className="empty-state">
                  <CircleDot size={22} />
                  <span>No patch proposals were returned by the backend.</span>
                </div>
              )}

              <div className="safety-note">
                <ShieldCheck size={15} />
                <span>
                  Approval is explicit. Staging and verification are separate operations.
                  The dashboard does not apply patches to the original repository.
                </span>
              </div>
            </section>
          )}

          {/* RELIABILITY */}
          {activeNav === 'Reliability' && (
            <section className="panel workspace-panel">
              <div className="panel-header">
                <div>
                  <div className="panel-kicker">FAULT INJECTION</div>
                  <h2>Reliability laboratory</h2>
                </div>
                <span className="panel-icon-muted">
                  <Cpu size={18} />
                </span>
              </div>

              <div className="metric-grid">
                <MetricCard
                  label="Available scenarios"
                  value={String(simulations.length)}
                  note="Loaded from FastAPI"
                  icon={<Cpu size={18} />}
                  accent="coral"
                />
                <MetricCard
                  label="API status"
                  value={apiState === 'connected' ? 'Online' : 'Offline'}
                  note="Backend connection"
                  icon={apiState === 'connected' ? <Wifi size={18} /> : <WifiOff size={18} />}
                  accent="green"
                />
                <MetricCard
                  label="Generated proposals"
                  value={String(proposals.length)}
                  note="Across recorded incidents"
                  icon={<FileCode2 size={18} />}
                  accent="blue"
                />
                <MetricCard
                  label="Verified patches"
                  value={String(verifiedCount)}
                  note="Passed verification"
                  icon={<ShieldCheck size={18} />}
                  accent="amber"
                />
              </div>

              {simulations.length > 0 ? (
                <div style={{ display: 'grid', gap: 10, padding: '0 18px 18px' }}>
                  {simulations.map((scenario) => (
                    <article
                      className="scenario-row"
                      key={scenario.scenario_id}
                      style={{
                        padding: 13,
                        border: '1px solid #2b303b',
                        borderRadius: 8,
                        background: '#191c25',
                      }}
                    >
                      <span className="scenario-icon">
                        <AlertTriangle size={15} />
                      </span>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <strong>
                          {scenario.name || scenario.title || label(scenario.scenario_id)}
                        </strong>
                        <span>
                          {scenario.description || 'Controlled failure simulation scenario'}
                        </span>
                        <span style={{ marginTop: 5 }}>
                          {label(scenario.category || 'Failure scenario')}
                          {' · '}
                          {label(scenario.severity || 'Severity not specified')}
                        </span>
                      </div>
                      <button
                        type="button"
                        style={primaryButtonStyle}
                        onClick={() => setDialog({ kind: 'runScenario', scenario })}
                        disabled={!!actionLoading}
                      >
                        {actionLoading === `scenario-${scenario.scenario_id}`
                          ? <LoaderCircle size={14} className="spin" />
                          : <Zap size={14} />}
                        Run recovery
                      </button>
                    </article>
                  ))}
                </div>
              ) : (
                <div className="empty-state">
                  <CircleDot size={22} />
                  <span>
                    {apiState === 'connected'
                      ? 'No simulation scenarios returned by the backend.'
                      : 'Waiting for backend connection.'}
                  </span>
                </div>
              )}

              <div className="safety-note">
                <ShieldCheck size={15} />
                <span>
                  Recovery orchestration creates an incident and a pending proposal.
                  Human approval is still required before staging.
                </span>
              </div>
            </section>
          )}

          <footer className="app-footer">
            <span>
              ROOTLY AI <span className="footer-version">OPERATIONS CONSOLE</span>
            </span>
            <span>
              <span className={`footer-status-dot ${apiState}`} />
              {apiState === 'connected'
                ? 'Connected to FastAPI'
                : apiState === 'offline'
                  ? 'Backend disconnected'
                  : 'Connecting to backend'}
            </span>
            <span>Human-in-the-loop · Isolated verification</span>
          </footer>
        </div>
      </main>

      {/* DIALOGS */}
      {dialog?.kind === 'approve' && (
        <Dialog
          title="Approve patch proposal"
          description="This records a human approval. It does not apply the patch or modify the original repository."
          onClose={() => setDialog(null)}
        >
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void performProposalAction('approve', dialog.proposal, {
                reviewer,
                note: reviewNote.trim() || null,
              })
            }}
          >
            <label style={formLabelStyle}>Reviewer</label>
            <input
              style={fieldStyle}
              value={reviewer}
              onChange={(event) => setReviewer(event.target.value)}
              minLength={1}
              maxLength={120}
              required
            />

            <label style={formLabelStyle}>Approval note (optional)</label>
            <textarea
              style={{ ...fieldStyle, minHeight: 90, resize: 'vertical' }}
              value={reviewNote}
              onChange={(event) => setReviewNote(event.target.value)}
              maxLength={2000}
              placeholder="Add your review note..."
            />

            <div style={dialogActionsStyle}>
              <button type="button" style={secondaryButtonStyle} onClick={() => setDialog(null)}>
                Cancel
              </button>
              <button type="submit" style={primaryButtonStyle} disabled={!!actionLoading || !reviewer.trim()}>
                {actionLoading === `approve-${dialog.proposal.proposal_id}`
                  ? <LoaderCircle size={14} className="spin" />
                  : <Check size={14} />}
                Confirm approval
              </button>
            </div>
          </form>
        </Dialog>
      )}

      {dialog?.kind === 'reject' && (
        <Dialog
          title="Reject patch proposal"
          description="A rejection reason is required and will be recorded in the proposal review history."
          onClose={() => setDialog(null)}
        >
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void performProposalAction('reject', dialog.proposal, {
                reviewer,
                reason: reviewNote.trim(),
              })
            }}
          >
            <label style={formLabelStyle}>Reviewer</label>
            <input
              style={fieldStyle}
              value={reviewer}
              onChange={(event) => setReviewer(event.target.value)}
              minLength={1}
              maxLength={120}
              required
            />

            <label style={formLabelStyle}>Reason for rejection</label>
            <textarea
              style={{ ...fieldStyle, minHeight: 110, resize: 'vertical' }}
              value={reviewNote}
              onChange={(event) => setReviewNote(event.target.value)}
              minLength={1}
              maxLength={2000}
              required
              placeholder="Explain why this proposal should be rejected..."
            />

            <div style={dialogActionsStyle}>
              <button type="button" style={secondaryButtonStyle} onClick={() => setDialog(null)}>
                Cancel
              </button>
              <button type="submit" style={primaryButtonStyle} disabled={!!actionLoading || !reviewNote.trim() || !reviewer.trim()}>
                <XCircle size={14} />
                Confirm rejection
              </button>
            </div>
          </form>
        </Dialog>
      )}

      {dialog?.kind === 'createIncident' && (
        <Dialog
          title="Create incident"
          description="Submit an incident to the existing investigation API. Rootly will investigate it and return the persisted incident."
          onClose={() => setDialog(null)}
        >
          <form onSubmit={(event) => void createIncident(event)}>
            <label style={formLabelStyle}>Incident title</label>
            <input
              style={fieldStyle}
              value={incidentTitle}
              onChange={(event) => setIncidentTitle(event.target.value)}
              minLength={5}
              maxLength={200}
              required
              placeholder="Describe the incident briefly"
            />

            <label style={formLabelStyle}>Description</label>
            <textarea
              style={{ ...fieldStyle, minHeight: 85, resize: 'vertical' }}
              value={incidentDescription}
              onChange={(event) => setIncidentDescription(event.target.value)}
              minLength={10}
              required
              placeholder="What happened?"
            />

            <label style={formLabelStyle}>Severity</label>
            <select
              style={fieldStyle}
              value={incidentSeverity}
              onChange={(event) => setIncidentSeverity(event.target.value)}
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>

            <label style={formLabelStyle}>Error message</label>
            <textarea
              style={{ ...fieldStyle, minHeight: 75, resize: 'vertical' }}
              value={incidentErrorMessage}
              onChange={(event) => setIncidentErrorMessage(event.target.value)}
              minLength={1}
              required
              placeholder="Paste the error message or traceback summary"
            />

            <div style={dialogActionsStyle}>
              <button type="button" style={secondaryButtonStyle} onClick={() => setDialog(null)}>
                Cancel
              </button>
              <button type="submit" style={primaryButtonStyle} disabled={actionLoading === 'create-incident'}>
                {actionLoading === 'create-incident'
                  ? <LoaderCircle size={14} className="spin" />
                  : <Plus size={14} />}
                Submit incident
              </button>
            </div>
          </form>
        </Dialog>
      )}

      {dialog?.kind === 'runScenario' && (
        <Dialog
          title="Run recovery orchestration?"
          description="This runs the selected controlled failure scenario, creates an incident, investigates it, and generates a pending patch proposal. It does not approve or apply a patch."
          onClose={() => setDialog(null)}
        >
          <div style={{ ...panelStyle, marginBottom: 16 }}>
            <strong style={{ fontSize: 12, color: '#e2e4ea' }}>
              {dialog.scenario.name || dialog.scenario.title || label(dialog.scenario.scenario_id)}
            </strong>
            <p style={{ color: '#9299a7', fontSize: 10, lineHeight: 1.6 }}>
              {dialog.scenario.description || 'Controlled failure simulation'}
            </p>
            <div style={{ color: '#858c99', fontSize: 9 }}>
              Scenario ID: {dialog.scenario.scenario_id}
            </div>
          </div>

          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start', color: '#8bc9a5', fontSize: 10, lineHeight: 1.6 }}>
            <ShieldCheck size={16} />
            <span>Human approval remains mandatory. Patch staging and verification are separate steps.</span>
          </div>

          <div style={dialogActionsStyle}>
            <button type="button" style={secondaryButtonStyle} onClick={() => setDialog(null)}>
              Cancel
            </button>
            <button
              type="button"
              style={primaryButtonStyle}
              onClick={() => void runScenario(dialog.scenario)}
              disabled={!!actionLoading}
            >
              {actionLoading === `scenario-${dialog.scenario.scenario_id}`
                ? <LoaderCircle size={14} className="spin" />
                : <Zap size={14} />}
              Confirm and run
            </button>
          </div>
        </Dialog>
      )}

      {dialog?.kind === 'report' && (
        <Dialog
          title="Recovery report"
          description={`Lifecycle report for proposal ${dialog.proposal.proposal_id}.`}
          onClose={() => {
            setDialog(null)
            setReportData(null)
          }}
        >
          {reportData ? (
            <pre
              style={{
                maxHeight: '55vh',
                overflow: 'auto',
                padding: 13,
                border: '1px solid #303541',
                borderRadius: 7,
                color: '#b9c0cb',
                background: '#0d1016',
                fontSize: 10,
                lineHeight: 1.6,
                whiteSpace: 'pre-wrap',
                overflowWrap: 'anywhere',
              }}
            >
              {JSON.stringify(reportData, null, 2)}
            </pre>
          ) : (
            <div className="inline-loading">
              <LoaderCircle size={15} className="spin" />
              Loading report…
            </div>
          )}
        </Dialog>
      )}

      {dialog?.kind === 'workspace' && (
        <Dialog title="Workspace" description="Current dashboard workspace information." onClose={() => setDialog(null)}>
          <InfoRow label="Workspace" value="Rootly workspace" />
          <InfoRow label="Environment" value="Personal environment" />
          <InfoRow label="Backend" value="FastAPI local development" />
          <InfoRow label="API base" value="/api (Vite proxy)" />
          <p style={smallMutedStyle}>
            This build uses one local workspace. Workspace switching and multi-user tenancy are not configured in the current backend.
          </p>
        </Dialog>
      )}

      {dialog?.kind === 'pipeline' && (
        <Dialog title="Agent pipeline" description="The incident recovery lifecycle represented by the current Rootly backend." onClose={() => setDialog(null)}>
          {[
            ['Incident intake', 'Incident submitted or received through webhook.'],
            ['Investigation', 'The orchestrator collects evidence and assesses the incident.'],
            ['Patch generation', 'A remediation proposal is generated and persisted.'],
            ['Human review', 'A reviewer explicitly approves or rejects the proposal.'],
            ['Isolated staging', 'An approved proposal is staged in a separate workspace.'],
            ['Docker verification', 'The staged changes are tested in an isolated container.'],
            ['Recovery report', 'The lifecycle and safety state can be retrieved.'],
          ].map(([title, detail], index) => (
            <div key={title} style={{ display: 'flex', gap: 12, padding: '10px 0', borderBottom: '1px solid #292e39' }}>
              <span style={{ color: '#e59a7d', fontSize: 11, fontWeight: 700 }}>{String(index + 1).padStart(2, '0')}</span>
              <div>
                <strong style={{ color: '#dce0e7', fontSize: 11 }}>{title}</strong>
                <p style={{ margin: '4px 0 0', color: '#89909d', fontSize: 10, lineHeight: 1.5 }}>{detail}</p>
              </div>
            </div>
          ))}
        </Dialog>
      )}

      {dialog?.kind === 'safety' && (
        <Dialog title="Execution safety" description="Safety boundaries currently represented by the backend workflow." onClose={() => setDialog(null)}>
          <SafetyItem title="Human approval required" detail="A proposal must be explicitly approved before it can be staged." />
          <SafetyItem title="Isolated staging" detail="Staging uses a separate workspace and does not modify the original repository." />
          <SafetyItem title="Docker verification" detail="Verification runs inside a disposable container with network access disabled." />
          <SafetyItem title="No automatic patch application" detail="The dashboard does not apply a generated patch to the original project." />
          <SafetyItem title="Auditable lifecycle" detail="Review, staging, and verification statuses are recorded by the backend." />
        </Dialog>
      )}

      {dialog?.kind === 'environment' && (
        <Dialog title="Environment details" description="Connection information for this local development dashboard." onClose={() => setDialog(null)}>
          <InfoRow label="Environment" value="Local development" />
          <InfoRow label="Backend address" value="127.0.0.1:8000" />
          <InfoRow label="Frontend address" value="localhost:5173" />
          <InfoRow label="Connection status" value={apiState === 'connected' ? 'Connected' : apiState === 'offline' ? 'Offline' : 'Connecting'} />
          <InfoRow label="API proxy" value="Vite /api → FastAPI" />
        </Dialog>
      )}

      {dialog?.kind === 'profile' && (
        <Dialog title="Workspace profile" description="Profile details shown by this local dashboard." onClose={() => setDialog(null)}>
          <InfoRow label="Profile" value="Workspace owner" />
          <InfoRow label="Role" value="Administrator" />
          <InfoRow label="Authentication" value="No dashboard sign-in configured" />
          <p style={smallMutedStyle}>
            These are local interface labels, not an authenticated identity or authorization claim from the backend.
          </p>
        </Dialog>
      )}

      {dialog?.kind === 'notifications' && (
        <Dialog title="Notifications" description="Current notifications derived from live dashboard state." onClose={() => setDialog(null)}>
          {notifications.length > 0 ? (
            notifications.map((item) => (
              <div key={item.id} style={{ padding: '11px 0', borderBottom: '1px solid #292e39' }}>
                <strong style={{ color: '#dce0e7', fontSize: 11 }}>{item.title}</strong>
                <p style={{ margin: '5px 0 0', color: '#89909d', fontSize: 10 }}>{item.detail}</p>
              </div>
            ))
          ) : (
            <div className="empty-state">
              <CheckCircle2 size={22} />
              <span>No current dashboard notifications.</span>
            </div>
          )}
        </Dialog>
      )}
    </div>
  )
}

const formLabelStyle: React.CSSProperties = {
  display: 'block',
  margin: '14px 0 6px',
  color: '#aeb4c0',
  fontSize: 10,
  fontWeight: 650,
}

const dialogActionsStyle: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'flex-end',
  flexWrap: 'wrap',
  gap: 8,
  marginTop: 20,
}

const smallMutedStyle: React.CSSProperties = {
  marginTop: 16,
  color: '#7f8795',
  fontSize: 10,
  lineHeight: 1.6,
}

function InfoRow({ label: title, value }: { label: string; value: string }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 15, padding: '11px 0', borderBottom: '1px solid #292e39' }}>
      <span style={{ color: '#858d9b', fontSize: 10 }}>{title}</span>
      <strong style={{ color: '#dce0e7', fontSize: 10, textAlign: 'right', overflowWrap: 'anywhere' }}>{value}</strong>
    </div>
  )
}

function SafetyItem({ title, detail }: { title: string; detail: string }) {
  return (
    <div style={{ display: 'flex', gap: 10, padding: '11px 0', borderBottom: '1px solid #292e39' }}>
      <ShieldCheck size={16} color="#80c49e" />
      <div>
        <strong style={{ color: '#dce0e7', fontSize: 11 }}>{title}</strong>
        <p style={{ margin: '4px 0 0', color: '#89909d', fontSize: 10, lineHeight: 1.5 }}>{detail}</p>
      </div>
    </div>
  )
}

function ProposalDetails({ proposal }: { proposal: PatchProposal }) {
  return (
    <div style={{ marginTop: 15, padding: 13, border: '1px solid #303541', borderRadius: 7, background: '#11141c' }}>
      {proposal.root_cause && (
        <div style={{ marginBottom: 13 }}>
          <strong style={detailHeadingStyle}>ROOT CAUSE</strong>
          <p style={detailParagraphStyle}>{proposal.root_cause}</p>
        </div>
      )}

      <div style={{ marginBottom: 13 }}>
        <strong style={detailHeadingStyle}>PATCH FILES</strong>
        {proposal.patches?.length ? (
          proposal.patches.map((patch, index) => (
            <div key={`${patch.file_path}-${index}`} style={{ marginTop: 9 }}>
              <strong style={{ color: '#d7dbe3', fontSize: 10 }}>
                {patch.file_path || `Patch ${index + 1}`}
              </strong>
              {patch.explanation && (
                <p style={detailParagraphStyle}>{patch.explanation}</p>
              )}
              {patch.diff && (
                <pre style={diffStyle}>{patch.diff}</pre>
              )}
            </div>
          ))
        ) : (
          <p style={detailParagraphStyle}>No patch file details were returned.</p>
        )}
      </div>

      <div style={{ marginBottom: 13 }}>
        <strong style={detailHeadingStyle}>TESTS TO RUN</strong>
        {proposal.tests_to_run?.length ? (
          <ul style={{ paddingLeft: 18, color: '#a5acb8', fontSize: 10, lineHeight: 1.7 }}>
            {proposal.tests_to_run.map((test, index) => <li key={index}>{test}</li>)}
          </ul>
        ) : (
          <p style={detailParagraphStyle}>No test commands listed.</p>
        )}
      </div>

      {proposal.limitations?.length ? (
        <div style={{ marginBottom: 13 }}>
          <strong style={detailHeadingStyle}>LIMITATIONS</strong>
          <ul style={{ paddingLeft: 18, color: '#d2ad7c', fontSize: 10, lineHeight: 1.7 }}>
            {proposal.limitations.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
        </div>
      ) : null}

      {proposal.safety && (
        <div>
          <strong style={detailHeadingStyle}>SAFETY METADATA</strong>
          <pre style={diffStyle}>{JSON.stringify(proposal.safety, null, 2)}</pre>
        </div>
      )}
    </div>
  )
}

const detailHeadingStyle: React.CSSProperties = {
  color: '#d98a70',
  fontSize: 9,
  letterSpacing: 1,
}

const detailParagraphStyle: React.CSSProperties = {
  margin: '6px 0 0',
  color: '#a5acb8',
  fontSize: 10,
  lineHeight: 1.65,
  whiteSpace: 'pre-wrap',
}

const diffStyle: React.CSSProperties = {
  maxHeight: 280,
  overflow: 'auto',
  marginTop: 8,
  padding: 11,
  border: '1px solid #303541',
  borderRadius: 6,
  color: '#b9c0cb',
  background: '#0b0e14',
  fontSize: 9,
  lineHeight: 1.6,
  whiteSpace: 'pre-wrap',
  overflowWrap: 'anywhere',
}

function IncidentList({
  incidents,
  total,
  globalTotal,
  selectedId,
  search,
  severityFilter,
  severityCounts,
  onSearch,
  onSeverity,
  onSelect,
  onViewAll,
  loading,
  showViewAll = false,
  compact = false,
}: {
  incidents: Incident[]
  total: number
  globalTotal: number
  selectedId: string | null
  search: string
  severityFilter: string
  severityCounts: Record<'critical' | 'high' | 'medium' | 'low', number>
  onSearch: (value: string) => void
  onSeverity: (value: string) => void
  onSelect: (id: string) => void
  onViewAll?: () => void
  loading: boolean
  showViewAll?: boolean
  compact?: boolean
}) {
  return (
    <section className="panel incidents-panel">
      <div className="panel-header">
        <div>
          <div className="panel-kicker">
            {compact ? 'OPERATIONS FEED' : 'INCIDENT MANAGEMENT'}
          </div>
          <h2>
            {compact ? 'Incident overview' : 'Matching incidents'}
            {' '}
            <span className="subtle-count">{total}</span>
          </h2>
        </div>

        {showViewAll && onViewAll && (
          <button className="text-button" onClick={onViewAll}>
            View all <ChevronRight size={14} />
          </button>
        )}
      </div>

      <div className="severity-strip">
        {(['critical', 'high', 'medium', 'low'] as const).map((level) => (
          <button
            key={level}
            className={`severity-segment ${level} ${severityFilter === level ? 'selected' : ''}`}
            onClick={() => onSeverity(severityFilter === level ? 'all' : level)}
          >
            <span className="severity-dot" />
            <span>{label(level)}</span>
            <strong>{severityCounts[level]}</strong>
          </button>
        ))}
      </div>

      <div className="incident-toolbar">
        <div className="search-box">
          <Search size={15} />
          <input
            value={search}
            onChange={(event) => onSearch(event.target.value)}
            placeholder="Search by title or incident ID..."
          />
          {search && (
            <button onClick={() => onSearch('')} aria-label="Clear search">
              <XCircle size={14} />
            </button>
          )}
        </div>

        <select
          className="filter-button"
          aria-label="Filter incidents by severity"
          value={severityFilter}
          onChange={(event) => onSeverity(event.target.value)}
        >
          <option value="all">All severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
      </div>

      <div className="incident-list">
        {loading && incidents.length === 0 ? (
          <div className="empty-state">
            <LoaderCircle className="spin" size={22} />
            <span>Loading incidents from API...</span>
          </div>
        ) : incidents.length === 0 ? (
          <div className="empty-state">
            <CircleDot size={22} />
            <span>No incidents match the current search or filters.</span>
          </div>
        ) : (
          incidents.map((incident) => (
            <button
              className={`incident-row ${selectedId === incident.incident_id ? 'selected' : ''}`}
              key={incident.incident_id}
              onClick={() => onSelect(incident.incident_id)}
            >
              <span className={`incident-severity ${severityClass(incident.severity)}`} />
              <span className="incident-main">
                <strong>{incident.title}</strong>
                <span>
                  <code>{incident.incident_id.slice(0, 8)}</code>
                  <span className="row-separator">·</span>
                  {formatDate(incident.updated_at || incident.created_at)}
                </span>
              </span>
              <span className={`status-pill ${statusClass(incident.status)}`}>
                {label(incident.status)}
              </span>
              <ChevronRight className="row-chevron" size={15} />
            </button>
          ))
        )}
      </div>

      <div className="panel-footer">
        <span>
          Showing {incidents.length} of {total} matching · {globalTotal} total
        </span>
        <span className="footer-live">
          <span />
          Backend synchronized
        </span>
      </div>
    </section>
  )
}

function IncidentDetails({
  incident,
  proposals,
  assessment,
  onOpenProposal,
  proposalLoading,
}: {
  incident: Incident | null
  proposals: PatchProposal[]
  assessment: unknown
  onOpenProposal: (proposal: PatchProposal) => void
  proposalLoading: boolean
}) {
  return (
    <section className="panel detail-panel">
      <div className="panel-header">
        <div>
          <div className="panel-kicker">INVESTIGATION</div>
          <h2>Incident details</h2>
        </div>
        <span className="detail-icon">
          <Activity size={17} />
        </span>
      </div>

      {incident ? (
        <div className="detail-content">
          <div className="detail-title-row">
            <span className={`severity-tag ${severityClass(incident.severity)}`}>
              {label(incident.severity)} severity
            </span>
            <span className="detail-time">{formatDate(incident.created_at)}</span>
          </div>

          <h3>{incident.title}</h3>

          <div className="detail-id">
            ID <code>{incident.incident_id}</code>
          </div>

          <div className="detail-section">
            <div className="detail-section-heading">
              <span>INVESTIGATION ASSESSMENT</span>
              <span className="section-rule" />
            </div>

            <div className="assessment-text">
              {typeof assessment === 'string' ? (
                decodeEntities(assessment)
              ) : assessment !== null && typeof assessment === 'object' ? (
                Object.entries(assessment as Record<string, unknown>).map(([key, value]) => (
                  <p key={key}>
                    <strong>{label(key)}: </strong>
                    {safeString(value)}
                  </p>
                ))
              ) : (
                'No investigation assessment is available for this incident yet.'
              )}
            </div>
          </div>

          {incident.investigation?.failure_reason && (
            <div className="detail-section">
              <div className="detail-section-heading">
                <span>FAILURE REASON</span>
                <span className="section-rule" />
              </div>
              <p className="assessment-text">{incident.investigation.failure_reason}</p>
            </div>
          )}

          <div className="detail-facts">
            <div>
              <span>Incident status</span>
              <strong>{label(incident.status)}</strong>
            </div>
            <div>
              <span>Evidence items</span>
              <strong>{incident.investigation?.evidence?.length ?? 0}</strong>
            </div>
            <div>
              <span>Patch proposals</span>
              <strong>{proposals.length}</strong>
            </div>
          </div>

          <div className="detail-section proposal-section">
            <div className="detail-section-heading">
              <span>REMEDIATION PROPOSALS</span>
              <span className="section-rule" />
            </div>

            {proposalLoading ? (
              <div className="inline-loading">
                <LoaderCircle size={15} className="spin" />
                Loading proposals
              </div>
            ) : proposals.length > 0 ? (
              proposals.map((proposal) => (
                <button
                  type="button"
                  className="proposal-mini"
                  key={proposal.proposal_id}
                  onClick={() => onOpenProposal(proposal)}
                  style={{
                    width: '100%',
                    textAlign: 'left',
                    color: 'inherit',
                    background: 'transparent',
                    cursor: 'pointer',
                  }}
                >
                  <span className="proposal-mini-icon">
                    <FileCode2 size={16} />
                  </span>
                  <span className="proposal-mini-copy">
                    <strong>{proposal.summary || 'Patch proposal'}</strong>
                    <span>
                      {getProposalLabel(proposal)} · {label(proposal.staging_status)}
                    </span>
                  </span>
                  <ChevronRight size={15} />
                </button>
              ))
            ) : (
              <div className="no-proposals">
                No patch proposals recorded for this incident.
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="empty-state detail-empty">
          <CircleDot size={23} />
          <span>Select an incident to inspect its details.</span>
        </div>
      )}
    </section>
  )
}

function ReliabilitySummary({
  simulations,
  apiState,
  onExplore,
  onRun,
}: {
  simulations: Simulation[]
  apiState: ApiState
  onExplore: () => void
  onRun: (scenario: Simulation) => void
}) {
  return (
    <section className="panel reliability-panel">
      <div className="panel-header">
        <div>
          <div className="panel-kicker">FAULT INJECTION</div>
          <h2>Reliability lab</h2>
        </div>
        <span className="panel-icon-muted">
          <Cpu size={17} />
        </span>
      </div>

      <div className="reliability-summary">
        <div className="reliability-number">{simulations.length}</div>
        <div>
          <strong>Available scenarios</strong>
          <span>Loaded from the backend API</span>
        </div>
        <button className="text-button" onClick={onExplore}>
          Explore <ChevronRight size={14} />
        </button>
      </div>

      {simulations.length > 0 ? (
        <div className="scenario-list">
          {simulations.slice(0, 3).map((scenario) => (
            <button
              type="button"
              className="scenario-row"
              key={scenario.scenario_id}
              onClick={() => onRun(scenario)}
              style={{
                width: '100%',
                border: 0,
                textAlign: 'left',
                color: 'inherit',
                background: 'transparent',
                cursor: 'pointer',
              }}
            >
              <span className="scenario-icon">
                <AlertTriangle size={14} />
              </span>
              <span style={{ minWidth: 0, flex: 1 }}>
                <strong>{scenario.name || scenario.title || label(scenario.scenario_id)}</strong>
                <span>{scenario.description || 'Failure simulation scenario'}</span>
              </span>
              <ChevronRight size={14} />
            </button>
          ))}
        </div>
      ) : (
        <div className="scenario-empty">
          {apiState === 'connected'
            ? 'No simulation scenarios returned.'
            : 'Waiting for backend connection.'}
        </div>
      )}
    </section>
  )
}

export default App
