import { useState } from 'react'
import { useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import apiClient from '@/services/apiClient'
import { meetingsService } from '@/services/meetings'
import type { MeetingAssistantAnswer } from '@/types'

interface Segment {
  id: string
  speaker: string | null
  text: string
  start: number
  observed: string
}

interface StackInsight {
  topic: string
  explanation: string
  reason: string
  sources: Segment[]
}

interface MeetingBrief {
  overview: Segment[]
  decisions: Segment[]
  tasks: Segment[]
  answers: Segment[]
  technology: StackInsight[]
  business: StackInsight[]
}

export function MeetingMemory({ id, live }: { id: string; live: boolean }) {
  const [search, setSearch] = useState('')
  const [minutes, setMinutes] = useState('')
  const [exportError, setExportError] = useState(false)
  const [diagramExportError, setDiagramExportError] = useState(false)
  const [aiExportError, setAiExportError] = useState(false)
  const [aiExportingFormat, setAiExportingFormat] = useState<string | null>(null)
  const [diagramExportingFormat, setDiagramExportingFormat] = useState<string | null>(null)
  async function exportReport(format: string, includeDiagram = false) {
    if (includeDiagram) setDiagramExportError(false)
    else setExportError(false)
    try {
      if (includeDiagram) setDiagramExportingFormat(format)
      const { data } = await apiClient.get<Blob>(`/api/v1/meetings/${id}/report.${format}`, {
        responseType: 'blob',
        params: includeDiagram ? { include_diagram: true } : undefined,
      })
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = `meeting-${id}${includeDiagram ? '-diagram-report' : ''}.${format}`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      if (includeDiagram) setDiagramExportError(true)
      else setExportError(true)
    } finally {
      if (includeDiagram) setDiagramExportingFormat(null)
    }
  }
  async function exportAiResponse(
    format: string,
    question: string,
    answer: string,
    citations: MeetingAssistantAnswer['citations'],
  ) {
    setAiExportError(false)
    setAiExportingFormat(format)
    try {
      const { data } = await apiClient.post<Blob>(
        `/api/v1/meetings/${id}/assistant/export.${format}`,
        { question, answer, citations },
        { responseType: 'blob' },
      )
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = `meeting-${id}-ai-response.${format}`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      setAiExportError(true)
    } finally {
      setAiExportingFormat(null)
    }
  }
  const [input, setInput] = useState('')
  const [question, setQuestion] = useState('')
  const [assistantInput, setAssistantInput] = useState('')
  const [answerLanguage, setAnswerLanguage] = useState('auto')
  const assistant = useMutation<MeetingAssistantAnswer, unknown, { question: string; minutes: string; language: string }>({
    mutationFn: ({ question, minutes: selectedMinutes, language }) => meetingsService.askAssistant(id, question, selectedMinutes, language),
  })
  const brief = useQuery({
    queryKey: ['meeting-brief', id, question, minutes],
    queryFn: async ({ signal }) => (await apiClient.get<MeetingBrief>(`/api/v1/meetings/${id}/brief`, {
      signal, params: { question, minutes: minutes || undefined },
    })).data,
    refetchInterval: live ? 8000 : false,
  })
  const result = useInfiniteQuery({
    queryKey: ['meeting-memory', id, search, minutes],
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ signal, pageParam }) => (await apiClient.get<Segment[]>(`/api/v1/meetings/${id}/memory`, {
      signal, params: { search, minutes: minutes || undefined, cursor: pageParam },
    })).data,
    getNextPageParam: (lastPage) => lastPage.length === 200 ? lastPage[0]?.id : undefined,
    refetchInterval: live ? (query) => query.state.data?.pages.length === 1 ? 4000 : false : false,
  })
  const transcriptRows = result.data?.pages.flatMap((page) => page) ?? []
  const assistantError = assistant.error && typeof assistant.error === 'object' &&
    'message' in assistant.error && typeof assistant.error.message === 'string'
    ? assistant.error.message
    : 'The assistant could not answer this question.'
  const isWholeMeetingSummary = assistant.variables?.question.startsWith('Summarize the complete meeting') ?? false
  const isOverviewAnswer = /summari[sz]e|summary|overview|recap|सारांश|मीटिंग का सार|बैठक का सार/i.test(
    assistant.variables?.question ?? '',
  )
  const assistantMatchesWindow = assistant.variables?.language === answerLanguage &&
    (isWholeMeetingSummary || assistant.variables?.minutes === minutes)
  const assistantIsPending = assistant.isPending && assistantMatchesWindow
  const briefSections: Array<{ key: string; label: string; rows: Segment[] }> = [
    { key: 'overview', label: 'Recent discussion', rows: brief.data?.overview ?? [] },
    { key: 'decisions', label: 'Decision statements', rows: brief.data?.decisions ?? [] },
    { key: 'tasks', label: 'Task statements', rows: brief.data?.tasks ?? [] },
    ...(question ? [{ key: 'answers', label: 'Evidence for your question', rows: brief.data?.answers ?? [] }] : []),
  ]
  return <section className="rounded-xl border bg-white p-5 space-y-3">
    <h2 className="font-bold">Meeting memory</h2>
    <div className="flex flex-wrap gap-3">
      <input aria-label="Search transcript" className="rounded border p-2" placeholder="Search transcript" value={search} onChange={e => setSearch(e.target.value)} />
      <select aria-label="Catch me up interval" className="rounded border p-2" value={minutes} onChange={e => setMinutes(e.target.value)}>
        <option value="">Latest 200 segments</option>
        <option value="5">Catch me up · last 5 recorded minutes</option>
        <option value="15">Last 15 recorded minutes</option>
      </select>
    </div>
    {result.isPending ? 'Loading transcript…' : result.isError ? 'Could not load the saved transcript.' :
      transcriptRows.length === 0 ? 'No saved segments match this view.' :
      <div className="space-y-3"><ol className="max-h-96 overflow-auto space-y-3">{transcriptRows.map(s => <li key={s.id}>
        <span className="text-xs font-semibold">{new Date(s.observed).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })} · +{Math.floor(s.start / 60)}:{String(Math.floor(s.start % 60)).padStart(2, '0')} · {s.speaker ?? 'Unidentified speaker'}</span>
        <p>{s.text}</p>
      </li>)}</ol>{result.hasNextPage && <button type="button" className="rounded border px-3 py-2 text-sm" disabled={result.isFetchingNextPage} onClick={() => void result.fetchNextPage()}>
        {result.isFetchingNextPage ? 'Loading older transcript…' : 'Load older transcript'}
      </button>}</div>}
    <div className="flex gap-3"><span>Download report</span>{['pdf', 'docx', 'md'].map(format =>
      <button key={format} className="underline" type="button" onClick={() => void exportReport(format)}>{format.toUpperCase()}</button>)}</div>
    {exportError && <p role="alert">Report download failed. Please try again.</p>}
    <div className="border-t pt-4 space-y-3">
      <div>
        <h3 className="font-semibold">Meeting brief</h3>
        <p className="text-xs text-surface-500">Search transcript evidence and inspect extracted decisions and tasks.</p>
      </div>
      <form className="flex flex-col gap-2 sm:flex-row" onSubmit={e => { e.preventDefault(); setQuestion(input.trim()) }}>
        <input className="min-w-0 flex-1 border rounded p-2" aria-label="Meeting question" maxLength={300} value={input} onChange={e => setInput(e.target.value)} placeholder="Find a topic, decision, or task" />
        <button type="submit" className="rounded bg-surface-100 px-3 py-2 text-sm font-medium hover:bg-surface-200">Find evidence</button>
      </form>
      {brief.isError && <p role="alert" className="text-sm text-red-700">Could not load the meeting brief.</p>}
      {brief.data && briefSections.map(({ key, label, rows }) =>
        <div key={key}><h4 className="font-medium">{label}</h4>
          {rows.length ? rows.map(s => <p key={s.id} className="text-sm text-surface-700">{Math.floor(s.start)}s · {s.speaker ?? 'Unidentified speaker'} · {s.text}</p>) : <p className="text-sm text-surface-500">No matching transcript evidence.</p>}
        </div>)}
      {brief.data && <div className="space-y-3 rounded-xl border border-surface-200 bg-surface-50 p-4" role="img" aria-label="Meeting technology and business concept map">
        <div>
          <h4 className="font-semibold">Technology and business map</h4>
          <p className="text-xs text-surface-500">Concepts are pulled from the transcript. Each card links back to the words that mentioned it.</p>
        </div>
        <div className="grid gap-3 md:grid-cols-[1fr_auto_1fr] md:items-stretch">
          <div className="rounded-lg border border-blue-200 bg-white p-3">
            <p className="mb-2 text-xs font-bold uppercase tracking-wide text-blue-800">Technology stack</p>
            {brief.data.technology.length ? <div className="space-y-2">{brief.data.technology.map((insight) => <article key={insight.topic} className="rounded-md bg-blue-50 p-2">
              <p className="text-sm font-semibold text-surface-900">{insight.topic}</p>
              <p className="text-xs text-surface-600">{insight.explanation}</p>
              <p className="text-xs text-surface-500">Why used: {insight.reason}</p>
              {insight.sources[0] && <p className="mt-1 border-l-2 border-blue-300 pl-2 text-xs text-surface-500">“{insight.sources[0].text}”</p>}
            </article>)}</div> : <p className="text-sm text-surface-500">No known technology terms found yet.</p>}
          </div>
          <div className="flex items-center justify-center text-xl text-brand-500" aria-hidden="true">→</div>
          <div className="rounded-lg border border-amber-200 bg-white p-3">
            <p className="mb-2 text-xs font-bold uppercase tracking-wide text-amber-800">Business topics</p>
            {brief.data.business.length ? <div className="space-y-2">{brief.data.business.map((insight) => <article key={insight.topic} className="rounded-md bg-amber-50 p-2">
              <p className="text-sm font-semibold text-surface-900">{insight.topic}</p>
              {insight.sources[0] && <p className="mt-1 border-l-2 border-amber-300 pl-2 text-xs text-surface-600">“{insight.sources[0].text}”</p>}
            </article>)}</div> : <p className="text-sm text-surface-500">No business topics found yet.</p>}
          </div>
        </div>
      </div>}
    </div>

    <div className="border-t pt-4 space-y-3">
      <div>
        <h3 className="font-semibold">Ask the AI assistant</h3>
        <p className="text-xs text-surface-500">Questions search the full saved transcript and cite source lines. Ollama runs a free model on your computer; OpenAI/Gemini remain optional.</p>
      </div>
      <form className="flex flex-col gap-2 sm:flex-row" onSubmit={e => {
        e.preventDefault()
        const prompt = assistantInput.trim()
        if (prompt) assistant.mutate({ question: prompt, minutes, language: answerLanguage })
      }}>
        <input className="min-w-0 flex-1 border rounded p-2" aria-label="Ask AI about the meeting" maxLength={500} value={assistantInput} onChange={e => setAssistantInput(e.target.value)} placeholder="Ask a question about this meeting" />
        <label className="flex items-center gap-2 text-xs text-surface-600">Answer language
          <input aria-label="Answer language" list="answer-language-options" className="w-24 rounded border p-2" value={answerLanguage} onChange={e => setAnswerLanguage(e.target.value)} placeholder="auto" />
          <datalist id="answer-language-options">{['auto', 'en', 'hi', 'es', 'fr', 'de', 'pt', 'ar', 'ja', 'zh', 'it', 'ru', 'ko', 'bn', 'ur', 'pa', 'ta', 'te', 'mr', 'tr', 'id', 'vi', 'th'].map(code => <option key={code} value={code} />)}</datalist>
        </label>
        <button type="submit" disabled={!assistantInput.trim() || assistantIsPending} className="rounded bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50">
          {assistantIsPending ? 'Asking…' : 'Ask AI'}
        </button>
      </form>
      <button type="button" disabled={assistantIsPending} className="rounded border border-brand-200 px-3 py-2 text-sm font-medium text-brand-700 hover:bg-brand-50 disabled:opacity-50" onClick={() => assistant.mutate({
        question: 'Summarize the complete meeting as a concise overview with key topics, decisions, and next actions.',
        minutes: '',
        language: answerLanguage,
      })}>
        Generate meeting overview
      </button>
      {assistant.isError && assistantMatchesWindow && <p role="alert" className="rounded bg-amber-50 p-3 text-sm text-amber-900">{assistantError}</p>}
      {assistant.data && assistantMatchesWindow && <div className="space-y-3 rounded-lg bg-brand-50/60 p-4" aria-live="polite">
        <div>
          <p className="text-xs text-surface-500">Question: {assistant.variables?.question}</p>
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-800">Answer</p>
          <p className="mt-1 whitespace-pre-wrap text-sm text-surface-800">{assistant.data.answer}</p>
        </div>
        {assistant.data.citations.length > 0 && !isOverviewAnswer && <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-surface-600">Transcript sources</p>
          {assistant.data.citations.map((citation) => <blockquote key={citation.id} className="border-l-2 border-brand-300 pl-3 text-sm text-surface-700">
            <p>“{citation.text}”</p>
            <footer className="mt-1 text-xs text-surface-500">{Math.floor(citation.start / 60)}:{String(Math.floor(citation.start % 60)).padStart(2, '0')} · {citation.speaker ?? 'Unidentified speaker'}</footer>
          </blockquote>)}
        </div>}
        <div className="flex flex-wrap items-center gap-2 border-t border-brand-100 pt-3 text-xs">
          <span className="font-medium text-surface-600">Download this AI answer:</span>
          {['pdf', 'docx', 'md'].map(format => <button
            key={format}
            type="button"
            disabled={aiExportingFormat !== null}
            className="rounded border border-brand-200 px-2.5 py-1.5 font-medium text-brand-700 hover:bg-brand-50 disabled:opacity-50"
            onClick={() => void exportAiResponse(
              format,
              assistant.variables?.question ?? '',
              assistant.data!.answer,
              isOverviewAnswer ? [] : assistant.data!.citations,
            )}
          >
            {aiExportingFormat === format ? 'Preparing…' : format.toUpperCase()}
          </button>)}
          {aiExportError && <span role="alert" className="text-red-700">AI answer download failed.</span>}
        </div>
      </div>}
      <div className="rounded-lg border border-indigo-100 bg-indigo-50/40 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-sm font-semibold text-surface-800">Generate full report with concept graph</p>
            <p className="text-xs text-surface-500">Includes the transcript, decisions, tasks, technology and business topics, plus a diagram.</p>
          </div>
          <div className="flex gap-2">{['pdf', 'docx', 'md'].map(format => <button
            key={format}
            type="button"
            disabled={diagramExportingFormat !== null}
            className="rounded border border-indigo-200 bg-white px-2.5 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
            onClick={() => void exportReport(format, true)}
          >
            {diagramExportingFormat === format ? 'Preparing…' : format.toUpperCase()}
          </button>)}</div>
        </div>
      </div>
      {diagramExportError && <p role="alert" className="text-sm text-red-700">Diagram report download failed. Please try again.</p>}
    </div>
  </section>
}
