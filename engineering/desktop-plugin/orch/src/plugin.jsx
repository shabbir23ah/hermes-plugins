/**
 * Engineering — the Hermes Desktop plugin for hermes-orch (id `orch`).
 *
 * Source of truth for plugin.js. Build: ./build.sh (esbuild; SDK + react external).
 *
 * Talks to the backend plugin (`hermes-plugin/orch`, REST under /api/plugins/orch/*) through
 * `ctx.rest`; the active project comes from the gateway (`projects.list`), like the old
 * read-only project-kanban plugin. Nothing here navigates or opens panels on background events.
 */

import {
  Badge, EmptyState, ErrorState, host, ROUTES_AREA, Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
  SIDEBAR_NAV_AREA, Tabs, TabsList, TabsTrigger, useQuery, useValue
} from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'

import { bind, getOverview, osNotify } from './api.js'
import {
  isRoleProfile, listProjects, notifyText, pickProject, parseApiError, ROLE_PROFILE_MESSAGE, ROLE_PROFILE_TITLE, snapshotStatuses,
  statusTransitions
} from './logic.js'
import { BoardView } from './views/BoardView.jsx'
import { errorText, QK, S } from './views/common.jsx'
import { PipelinesView } from './views/PipelinesView.jsx'
import { RulesView } from './views/RulesView.jsx'
import { SettingsView } from './views/SettingsView.jsx'
import { TaskPanel } from './views/TaskPanel.jsx'
import { DraftBadgeCount, TeamView } from './views/TeamView.jsx'

const ID = 'orch'
const PATH = '/orch'
const POLL_MS = 5000

const TABS = [
  { id: 'board', label: 'Board' },
  { id: 'team', label: 'Team' },
  { id: 'pipelines', label: 'Pipelines' },
  { id: 'rules', label: 'Rules' },
  { id: 'settings', label: 'Settings' }
]

// ---- native notifications on status changes (in memory only) ------------------

const seen = new Map() // `${profile}|${slug}` -> Map(task_id -> status)
let pageMounted = 0

/** Feed one poll of a project's tasks; the first poll for a key only baselines. */
function observe(key, projectName, tasks) {
  const prev = seen.get(key) ?? null
  seen.set(key, snapshotStatuses(tasks))
  for (const t of statusTransitions(prev, tasks)) osNotify(notifyText(t, projectName))
}

async function backgroundPoll() {
  if (pageMounted > 0) return // the open page polls and observes by itself
  const profile = host.state.profile.get()
  if (isRoleProfile(profile)) return
  const all = listProjects(await host.request('projects.list', { profile }))
  for (const project of all.filter(p => p.board)) {
    try {
      const overview = await getOverview(project.slug)
      observe(`${profile}|${project.slug}`, project.name, overview?.tasks || [])
    } catch {
      // one project failing must not stop notifications for the others
    }
  }
}

// ---- remembered project choice (per profile, this machine only) -------------------

const choiceKey = profile => `hermes.orch.project.${profile || 'default'}`

function readChoice(profile) {
  try {
    return window.localStorage.getItem(choiceKey(profile))
  } catch {
    return null
  }
}

function saveChoice(profile, id) {
  try {
    window.localStorage.setItem(choiceKey(profile), id)
  } catch {
    // storage unavailable: the choice just lasts for this session
  }
}

// ---- page ------------------------------------------------------------------------

function ProjectPicker({ projects, project, onPick }) {
  if (!projects.length) return <span style={{ fontSize: '0.875rem', fontWeight: 600 }}>Engineering</span>
  return (
    <div style={{ minWidth: 200 }}>
      <Select onValueChange={onPick} value={project ? project.id : undefined}>
        <SelectTrigger aria-label="Project">
          <SelectValue placeholder="Choose a project" />
        </SelectTrigger>
        <SelectContent>
          {projects.map(p => (
            <SelectItem key={p.id} value={p.id}>
              {p.name}
              {p.board ? '' : ' (no board)'}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

function TopBar({ projects, project, onPick, tab, onTab }) {
  return (
    <div style={{ ...S.between, padding: '8px 16px', borderBottom: '1px solid var(--ui-stroke-secondary)' }}>
      <div style={{ ...S.row, gap: 10, minWidth: 0 }}>
        <ProjectPicker onPick={onPick} project={project} projects={projects} />
        {project?.board ? <span style={S.muted}>board {project.board}</span> : null}
      </div>
      <Tabs onValueChange={onTab} value={tab}>
        <TabsList>
          {TABS.map(t => (
            <TabsTrigger key={t.id} value={t.id}>
              {t.label}
              {t.id === 'team' ? <DraftBadgeCount /> : null}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
    </div>
  )
}

function Page() {
  const profile = useValue(host.state.profile)
  const roleProfile = isRoleProfile(profile)
  const [tab, setTab] = useState('board')
  const [selectedId, setSelectedId] = useState(null)
  const [chosenId, setChosenId] = useState(() => readChoice(profile))

  useEffect(() => {
    pageMounted += 1
    return () => {
      pageMounted -= 1
    }
  }, [])

  const projects = useQuery({
    queryKey: [QK, 'projects', profile],
    queryFn: () => host.request('projects.list', { profile }),
    enabled: !roleProfile,
    refetchInterval: POLL_MS
  })
  useEffect(() => {
    setChosenId(readChoice(profile))
  }, [profile])
  const allProjects = listProjects(projects.data)
  const project = pickProject(projects.data, chosenId)
  const onPick = id => {
    saveChoice(profile, id)
    setChosenId(id)
  }
  const slug = project?.slug ?? null
  const hasBoard = Boolean(project?.board)

  const overview = useQuery({
    queryKey: [QK, 'overview', profile, slug],
    queryFn: async () => {
      const data = await getOverview(slug)
      observe(`${profile}|${slug}`, project.name, data?.tasks || [])
      return data
    },
    enabled: !roleProfile && Boolean(slug) && hasBoard,
    refetchInterval: POLL_MS
  })

  useEffect(() => {
    setSelectedId(null)
  }, [slug, profile])

  if (roleProfile) {
    return <EmptyState description={ROLE_PROFILE_MESSAGE} title={ROLE_PROFILE_TITLE} />
  }
  if (projects.isError) return <ErrorState description={errorText(projects.error)} title="Could not load projects" />
  if (projects.isPending) return <EmptyState title="Loading…" />

  const notInstalled = overview.isError && parseApiError(overview.error).notInstalled
  const noProject = !project
  // Team and Settings are global (not per project); the others need an active project.
  const needsProject = tab === 'board' || tab === 'pipelines' || tab === 'rules'

  let body
  if (noProject && needsProject) {
    body = <EmptyState description="Choose a project in the menu at the top left." title="No project selected" />
  } else if (notInstalled) {
    body = (
      <ErrorState
        description={`${parseApiError(overview.error).message}. Install the orch backend plugin, then reload Hermes.`}
        title="orch backend not installed"
      />
    )
  } else if (tab === 'board') {
    body = (
      <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
        <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          {overview.isError ? <ErrorState description={errorText(overview.error)} title="Could not load the board" /> : null}
          <BoardView onSelect={setSelectedId} overview={overview.data} project={project} selectedId={selectedId} />
        </div>
        {selectedId ? <TaskPanel onClose={() => setSelectedId(null)} pipelines={overview.data?.pipelines || []} roles={overview.data?.roles || []} taskId={selectedId} /> : null}
      </div>
    )
  } else if (tab === 'team') {
    body = (
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
        <TeamView />
      </div>
    )
  } else if (tab === 'pipelines') {
    body = (
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
        {hasBoard ? <PipelinesView overview={overview.data} project={project} /> : <EmptyState description="Create the board on the Board tab first." title="No board yet" />}
      </div>
    )
  } else if (tab === 'rules') {
    body = (
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
        <RulesView project={project} />
      </div>
    )
  } else {
    body = (
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
        <SettingsView overview={overview.data} />
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0, color: 'var(--ui-text-primary)' }}>
      <TopBar onPick={onPick} onTab={setTab} project={project} projects={allProjects} tab={tab} />
      {body}
    </div>
  )
}

export default {
  id: ID,
  name: 'Engineering',
  description: 'Run your engineering roles and pipelines: board, team, pipelines, rules and notifications.',
  defaultEnabled: true,
  register(ctx) {
    bind(ctx, () => host.state.profile.get())
    ctx.register({
      id: 'page',
      area: ROUTES_AREA,
      data: { path: PATH },
      title: 'Engineering',
      render: () => <Page />
    })
    ctx.register({
      id: 'nav',
      area: SIDEBAR_NAV_AREA,
      order: 51,
      data: { codicon: 'rocket', label: 'Engineering', path: PATH }
    })

    // Native alerts for status changes while the page is closed. Errors are expected when the
    // backend is missing or no project is active, so they are swallowed.
    const timer = setInterval(() => {
      backgroundPoll().catch(() => {})
    }, POLL_MS)
    ctx.onDispose(() => clearInterval(timer))
  }
}
