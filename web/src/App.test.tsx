// The page, driven like a user would, with fetch mocked. IDs refer to UI-xx in docs/edgecase.md.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import type { RecommendationItem, RecommendationResponse } from './lib/types'

const META: Record<string, unknown> = {
  '/api/meta/locations': { locations: [{ name: 'BTM', count: 725 }, { name: 'Indiranagar', count: 600 }] },
  '/api/meta/cuisines': { cuisines: [{ name: 'chinese', count: 10 }, { name: 'north indian', count: 20 }] },
  '/api/meta/listing-types': { listing_types: [{ name: 'Delivery', count: 30 }, { name: 'Dine-out', count: 25 }] },
  '/api/meta/budgets': {
    budgets: [
      { value: 'low', min_cost: null, max_cost: 300 },
      { value: 'medium', min_cost: 301, max_cost: 600 },
      { value: 'high', min_cost: 601, max_cost: null },
    ],
  },
}

function item(rank: number, over: Partial<RecommendationItem> = {}): RecommendationItem {
  return {
    rank,
    restaurant_id: `r_${String(rank).padStart(12, '0')}`,
    name: `Place ${rank}`,
    locality: 'BTM',
    cuisines: ['chinese'],
    cuisines_display: 'Chinese',
    rating: 4.2,
    votes: 1500,
    cost_for_two: 400,
    rest_type: 'Casual Dining',
    listing_types: ['Delivery', 'Dine-out'],
    explanation: `Great noodles at number ${rank}.`,
    fit_highlights: ['Chinese', '₹400 for two'],
    ai_explanation: true,
    url: 'https://www.zomato.com/bangalore/place',
    ...over,
  }
}

function response(over: Partial<RecommendationResponse> = {}): RecommendationResponse {
  return {
    items: [item(1), item(2)],
    summary: 'Both are tasty and cheap.',
    location: 'BTM',
    relaxations: [],
    notes: [],
    ai_generated: true,
    candidates_considered: 12,
    request_id: 'req123',
    ...over,
  }
}

type Reply = { status: number; body: unknown } | Error
const json = (status: number, body: unknown) => ({ status, body })

let replies: Reply[]
let calls: unknown[]
let metaFails: boolean

beforeEach(() => {
  replies = []
  calls = []
  metaFails = false
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.startsWith('/api/meta/')) {
        if (metaFails) throw new TypeError('Failed to fetch')
        return new Response(JSON.stringify(META[url]), { status: 200 })
      }
      calls.push(JSON.parse(String(init?.body)))
      const reply = replies.shift()!
      if (reply instanceof Error) throw reply
      return new Response(JSON.stringify(reply.body), {
        status: reply.status,
        headers: { 'x-request-id': 'rid-1' },
      })
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

async function start() {
  const user = userEvent.setup()
  render(<App />)
  await screen.findByRole('form', { name: 'Your preferences' })
  return user
}

async function chooseLocation(user: ReturnType<typeof userEvent.setup>, name = 'BTM') {
  await user.click(screen.getByRole('combobox', { name: /location/i }))
  await user.click(screen.getByRole('option', { name: new RegExp(`^${name} \\(`) }))
}

const submitButton = () => screen.getByRole('button', { name: /get recommendations|finding places/i })

async function search(user: ReturnType<typeof userEvent.setup>, name = 'BTM') {
  await chooseLocation(user, name)
  await user.click(submitButton())
  await waitFor(() => expect(submitButton()).toHaveTextContent('Get recommendations'))
}

describe('first load', () => {
  it('shows the form with choices from the API', async () => {
    const user = await start()
    // One heading for phones (above the form), one for desktop (beside it); CSS shows one.
    expect(screen.getAllByRole('heading', { name: 'Find a restaurant in Bangalore' })).toHaveLength(2)
    expect(screen.getAllByRole('radio').map((r) => r.getAttribute('aria-label'))).toEqual([
      'Any',
      'Low · up to ₹300',
      'Medium · ₹301–₹600',
      'High · ₹601+',
    ])
    await user.click(screen.getByRole('combobox', { name: /location/i }))
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['BTM (725)', 'Indiranagar (600)'])
    await user.click(screen.getByRole('combobox', { name: /cuisines/i }))
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Chinese', 'North Indian'])
    expect(screen.getByRole('button', { name: 'Delivery' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('disables the button until a location is chosen (UI-03)', async () => {
    const user = await start()
    expect(submitButton()).toBeDisabled()
    expect(screen.getByText('Choose a location to start.')).toBeInTheDocument()
    await chooseLocation(user)
    expect(submitButton()).toBeEnabled()
  })

  it('offers a retry when the choices cannot load (UI-02)', async () => {
    metaFails = true
    const user = userEvent.setup()
    render(<App />)
    expect(await screen.findByText('Could not load the choices for the form.')).toBeInTheDocument()
    metaFails = false
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('form', { name: 'Your preferences' })).toBeInTheDocument()
  })
})

describe('searching', () => {
  it('sends the payload and shows the cards', async () => {
    replies.push(json(200, response()))
    const user = await start()
    await chooseLocation(user)
    await user.click(screen.getByRole('combobox', { name: /cuisines/i }))
    await user.click(screen.getByRole('option', { name: 'Chinese' }))
    await user.click(screen.getByRole('button', { name: 'Delivery' }))
    await user.click(screen.getByRole('radio', { name: /^Low/ }))
    fireEvent.change(screen.getByRole('slider', { name: /minimum rating/i }), { target: { value: '4' } })
    await user.type(screen.getByRole('textbox', { name: /anything else/i }), 'quick lunch')
    await user.click(submitButton())

    expect(await screen.findByRole('heading', { name: 'Top picks in BTM' })).toBeInTheDocument()
    expect(calls).toEqual([
      {
        location: 'BTM',
        top_k: 5,
        budget: 'low',
        cuisines: ['chinese'],
        listing_types: ['Delivery'],
        min_rating: 4,
        additional_preferences: 'quick lunch',
      },
    ])
    expect(screen.getAllByRole('article')).toHaveLength(2) // UI-10: no empty slots
    const card = within(screen.getByRole('article', { name: '#1 Place 1' }))
    expect(card.getByText('★ 4.2')).toBeInTheDocument()
    expect(card.getByText('(1,500 votes)')).toBeInTheDocument()
    expect(card.getAllByText('₹400 for two').length).toBeGreaterThan(0)
    expect(screen.getByText('Both are tasty and cheap.')).toBeInTheDocument()
    expect(submitButton()).toBeEnabled() // UI-04
  })

  it('shows a loading state and allows one request at a time (UI-04, UI-05)', async () => {
    let release!: (r: Response) => void
    const user = await start()
    vi.mocked(fetch).mockImplementationOnce(
      () => new Promise<Response>((resolve) => (release = resolve)),
    )
    await chooseLocation(user)
    await user.click(submitButton())
    expect(submitButton()).toBeDisabled()
    expect(submitButton()).toHaveTextContent('Finding places…')
    expect(screen.getByText('Finding the best places…')).toBeInTheDocument()
    release(new Response(JSON.stringify(response()), { status: 200 }))
    expect(await screen.findByRole('heading', { name: 'Top picks in BTM' })).toBeInTheDocument()
  })

  it('notes when AI explanations are unavailable (UI-08)', async () => {
    replies.push(json(200, response({ ai_generated: false, summary: 'Top 2 matches.' })))
    const user = await start()
    await search(user)
    expect(screen.getByText(/AI explanations are unavailable/)).toBeInTheDocument()
    expect(screen.getByText('Place 1')).toBeInTheDocument()
  })

  it('marks one template card inside an AI result', async () => {
    replies.push(json(200, response({ items: [item(1), item(2, { ai_explanation: false })] })))
    const user = await start()
    await search(user)
    expect(screen.getAllByText(/Standard description/)).toHaveLength(1)
  })

  it('shows relaxations and input corrections (UI-09)', async () => {
    replies.push(
      json(
        200,
        response({
          relaxations: ['No low-budget matches, so medium-budget places are included too.'],
          notes: ['Showing results for "BTM".'],
        }),
      ),
    )
    const user = await start()
    await search(user)
    expect(screen.getByText('Some filters were loosened to find enough places:')).toBeInTheDocument()
    expect(screen.getByText(/medium-budget places are included/)).toBeInTheDocument()
    expect(screen.getByText('Showing results for "BTM".')).toBeInTheDocument()
  })

  it('shows tips for an empty result (UI-07)', async () => {
    replies.push(json(200, response({ items: [], summary: 'No restaurants in BTM match.', ai_generated: false })))
    const user = await start()
    fireEvent.change(screen.getByRole('slider', { name: /minimum rating/i }), { target: { value: '4.5' } })
    await search(user)
    expect(screen.getByText('No restaurants in BTM match.')).toBeInTheDocument()
    expect(screen.getByText('Lower the minimum rating.')).toBeInTheDocument()
  })

  it('handles a missing rating and cost (UI-12)', async () => {
    replies.push(json(200, response({ items: [item(1, { rating: null, cost_for_two: null, url: null })] })))
    const user = await start()
    await search(user)
    const card = screen.getByRole('article')
    expect(card).toHaveTextContent('Not rated yet')
    expect(card).toHaveTextContent('Cost not available')
    expect(card.textContent).not.toMatch(/None|null|NaN/)
    expect(within(card).queryByRole('link')).toBeNull()
  })

  it('shows HTML and Markdown as plain text (UI-14)', async () => {
    replies.push(
      json(
        200,
        response({
          items: [item(1, { name: '**Bold** <script>x</script>', explanation: 'Try $5 :red[deal] # now', fit_highlights: ['a]b'] })],
        }),
      ),
    )
    const user = await start()
    await search(user)
    const card = screen.getByRole('article')
    expect(card).toHaveTextContent('**Bold** <script>x</script>')
    expect(card.querySelector('script')).toBeNull()
    expect(card).toHaveTextContent('Try $5 :red[deal] # now')
  })

  it('only links https URLs', async () => {
    replies.push(json(200, response({ items: [item(1, { url: 'javascript:alert(1)' }), item(2)] })))
    const user = await start()
    await search(user)
    const links = screen.getAllByRole('link', { name: /view on zomato/i })
    expect(links).toHaveLength(1)
    expect(links[0]).toHaveAttribute('href', 'https://www.zomato.com/bangalore/place')
    expect(links[0]).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('marks results as out of date when preferences change (UI-16)', async () => {
    replies.push(json(200, response()))
    const user = await start()
    await search(user)
    expect(screen.queryByText('Your preferences have changed.')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Delivery' }))
    expect(screen.getByText('Your preferences have changed.')).toBeInTheDocument()
    expect(screen.getByText('Place 1')).toBeInTheDocument() // old results stay until the next search
  })

  it('caps the notes at 300 characters (UI-13)', async () => {
    const user = await start()
    const notes = screen.getByRole('textbox', { name: /anything else/i })
    expect(notes).toHaveAttribute('maxLength', '300')
    await user.type(notes, 'hello')
    expect(screen.getByText('5 / 300')).toBeInTheDocument()
  })
})

describe('evidence', () => {
  it('shows the cited review, dishes and services under the explanation', async () => {
    replies.push(
      json(
        200,
        response({
          items: [
            item(1, {
              explanation: 'Diners mention the dim, cosy lighting.',
              review_snippets: ['Dim lighting, very cosy.', 'Great beer.'],
              review_cited: true,
              popular_dishes: ['Nachos', 'Pesto Pizza'],
              book_table: true,
              online_order: true,
            }),
          ],
        }),
      ),
    )
    const user = await start()
    await search(user)
    const card = within(screen.getByRole('article'))
    const quote = card.getByText('“Dim lighting, very cosy.”')
    expect(quote.closest('figure')).toHaveTextContent('From a diner review')
    expect(card.getByText('Nachos · Pesto Pizza')).toBeInTheDocument()
    expect(card.getByText(/Table booking · Online ordering/)).toBeInTheDocument()
    // The other review is folded away until asked for.
    const more = card.getByText('Another diner review')
    expect(card.getByText('“Great beer.”')).not.toBeVisible()
    await user.click(more)
    expect(card.getByText('“Great beer.”')).toBeVisible()
  })

  it('does not present an uncited review as the reason', async () => {
    replies.push(
      json(200, response({ items: [item(1, { review_snippets: ['Nice.', 'Good.'], review_cited: false, popular_dishes: [] })] })),
    )
    const user = await start()
    await search(user)
    const card = screen.getByRole('article')
    expect(card.querySelector('figure')).toBeNull()
    expect(within(card).getByText('Read 2 diner reviews')).toBeInTheDocument()
    expect(card).not.toHaveTextContent('Diners order')
  })

  it('shows review text literally (UI-14)', async () => {
    replies.push(
      json(200, response({ items: [item(1, { review_snippets: ['<img src=x onerror=alert(1)> **wow**'], review_cited: true })] })),
    )
    const user = await start()
    await search(user)
    const card = screen.getByRole('article')
    expect(card.querySelector('img')).toBeNull()
    expect(card).toHaveTextContent('<img src=x onerror=alert(1)> **wow**')
  })
})

describe('errors', () => {
  it('keeps the form usable when the API is unreachable (UI-01)', async () => {
    replies.push(new TypeError('Failed to fetch'))
    const user = await start()
    await search(user)
    expect(screen.getByRole('alert')).toHaveTextContent('Service unavailable, please try again')
    expect(submitButton()).toBeEnabled()
  })

  it('treats a 503 as unavailable', async () => {
    replies.push(json(503, { error: 'data_unavailable', message: 'Not loaded yet.', request_id: 'r5' }))
    const user = await start()
    await search(user)
    expect(screen.getByRole('alert')).toHaveTextContent('Service unavailable')
    expect(screen.getByRole('alert')).toHaveTextContent('Not loaded yet.')
  })

  it('makes 422 suggestions clickable (UI-06)', async () => {
    replies.push(
      json(422, {
        error: 'invalid_preference',
        message: '"Koramangla" is not a location.',
        request_id: 'r9',
        field: 'location',
        suggestions: ['Indiranagar', 'BTM'],
      }),
      json(200, response({ location: 'Indiranagar' })),
    )
    const user = await start()
    await search(user)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('is not a location')
    expect(alert).toHaveTextContent('Request ID: rid-1')
    const buttons = within(alert).getAllByRole('button')
    expect(buttons.map((b) => b.textContent)).toEqual(['Indiranagar', 'BTM'])
    await user.click(buttons[0])
    expect(await screen.findByRole('heading', { name: 'Top picks in Indiranagar' })).toBeInTheDocument()
    expect(calls.at(-1)).toMatchObject({ location: 'Indiranagar' })
    expect(screen.getByRole('combobox', { name: /location/i })).toHaveValue('Indiranagar (600)')
  })

  it('lists validation details', async () => {
    replies.push(
      json(422, {
        error: 'invalid_request',
        message: 'Some fields are invalid.',
        request_id: 'r8',
        details: [{ field: 'min_rating', message: 'Too high' }],
      }),
    )
    const user = await start()
    await search(user)
    expect(screen.getByRole('alert')).toHaveTextContent('Some fields are invalid.')
    expect(screen.getByText('min_rating: Too high')).toBeInTheDocument()
  })
})
