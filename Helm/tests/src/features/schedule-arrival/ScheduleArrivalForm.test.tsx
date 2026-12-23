import { fireEvent, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { http } from "msw"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { Vessel } from "@/entities/vessel"
import { ScheduleArrivalForm } from "@/features/schedule-arrival"
import { issueToken } from "@/mocks/db"
import { server } from "@/mocks/node"
import { setTokenProvider } from "@/shared/api"
import { renderWithProviders } from "@/shared/testing"

describe("ScheduleArrivalForm", () => {
  beforeEach(() => {
    const token = issueToken()
    setTokenProvider(() => token)
  })

  it("blocks an empty submission with field messages", async () => {
    const onScheduled = vi.fn()
    renderWithProviders(<ScheduleArrivalForm onScheduled={onScheduled} />)

    fireEvent.click(screen.getByRole("button", { name: "Schedule arrival" }))

    expect(await screen.findByText("Name the vessel (at least 2 characters).")).toBeInTheDocument()
    expect(onScheduled).not.toHaveBeenCalled()
  })

  it("schedules a valid arrival and hands the created vessel to the caller", async () => {
    const onScheduled = vi.fn()
    renderWithProviders(<ScheduleArrivalForm onScheduled={onScheduled} />)

    await userEvent.type(screen.getByLabelText("Vessel name"), "New Caller")
    await userEvent.type(screen.getByLabelText("Flag state"), "Ashvane")
    fireEvent.change(screen.getByLabelText("Estimated arrival"), { target: { value: "2026-08-15T10:30" } })

    fireEvent.click(screen.getByRole("button", { name: "Schedule arrival" }))

    await waitFor(() => {
      expect(onScheduled).toHaveBeenCalledTimes(1)
    })

    const created = onScheduled.mock.calls[0]?.[0] as Vessel
    expect(created.name).toBe("New Caller")
    expect(created.status).toBe("due")
    expect(created.cargo).toBeNull()
  })

  it("takes no second submission while the first is on its way", async () => {
    // The answer is held on a promise this case resolves, never on a clock, so the form stays in
    // flight for exactly as long as the reading takes. A handler placed ahead of the backend's own
    // that answers nothing hands the request on, so the backend's real answer follows the release.
    let release = (): void => undefined
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    let asked = 0
    server.use(
      http.post("/api/arrivals", async () => {
        asked += 1
        await held
      }),
    )
    const onScheduled = vi.fn()
    renderWithProviders(<ScheduleArrivalForm onScheduled={onScheduled} />)

    await userEvent.type(screen.getByLabelText("Vessel name"), "New Caller")
    await userEvent.type(screen.getByLabelText("Flag state"), "Ashvane")
    fireEvent.change(screen.getByLabelText("Estimated arrival"), { target: { value: "2026-08-15T10:30" } })

    fireEvent.click(screen.getByRole("button", { name: "Schedule arrival" }))
    fireEvent.click(await screen.findByRole("button", { name: "Scheduling" }))

    expect(onScheduled).not.toHaveBeenCalled()

    release()

    await waitFor(() => {
      expect(onScheduled).toHaveBeenCalledTimes(1)
    })
    expect(asked).toBe(1)
    expect(await screen.findByRole("button", { name: "Schedule arrival" })).toBeEnabled()
  })
})
