import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { Simulation } from "@/types/simulation.ts";
import { SimulationDetails } from "./SimulationDetails.tsx";
import { SimulationListItemComponent } from "./SimulationListItemComponent.tsx";

const useSimulationMock = vi.fn();

vi.mock("react-router", async () => {
  const actual = await vi.importActual<typeof import("react-router")>("react-router");
  return {
    ...actual,
    useParams: () => ({ simulationId: "1" }),
  };
});

vi.mock("@/features/simulations/hooks.ts", () => ({
  useSimulation: (...args: unknown[]) => useSimulationMock(...args),
}));

vi.mock("@/hooks/websocket.ts", () => ({
  useWebSocketStream: () => ({
    send: vi.fn(),
    stream: {
      [Symbol.asyncIterator]: () => ({
        next: () => new Promise(() => {}),
      }),
    },
  }),
}));

vi.mock("@/features/simulations/SimulationTabbedContainer.tsx", () => ({
  default: () => <div data-testid="simulation-tabs" />,
}));

function makeSimulation(overrides: Partial<Simulation> = {}): Simulation {
  return {
    id: 1,
    createdAt: "2026-12-17T10:00:00Z",
    updatedAt: "2026-12-17T10:00:00Z",
    status: "new",
    currentStep: 0,
    officeRetentionSensitivity: 5,
    socialInfluenceSusceptibility: 0.5,
    simulationStartDate: "2016-12-17",
    timestampGenerator: "simulator.timestamps.FixedDeltaTimestampGenerator",
    timestampGeneratorKwargs: null,
    params: [],
    label: "random simulation 1",
    ...overrides,
  };
}

describe("SimulationDetails schedule metadata", () => {
  it("displays start date and default 90-day step interval when kwargs are null", () => {
    useSimulationMock.mockReturnValue({
      data: makeSimulation(),
      refetch: vi.fn(),
    });

    render(<SimulationDetails updateSimulationStep={vi.fn()} />);

    expect(screen.getByText(/Start date:/)).toHaveTextContent(
      "Start date: 2016-12-17 · Step interval: 90 days",
    );
  });

  it("displays custom step interval from timestampGeneratorKwargs", () => {
    useSimulationMock.mockReturnValue({
      data: makeSimulation({
        simulationStartDate: "2019-06-01",
        timestampGeneratorKwargs: { days: 30 },
      }),
      refetch: vi.fn(),
    });

    render(<SimulationDetails updateSimulationStep={vi.fn()} />);

    expect(screen.getByText(/Start date:/)).toHaveTextContent(
      "Start date: 2019-06-01 · Step interval: 30 days",
    );
  });
});

describe("SimulationListItemComponent", () => {
  it("renders start date and step interval summary", () => {
    render(
      <MemoryRouter>
        <ul>
          <SimulationListItemComponent
            item={{
              id: 1,
              status: "new",
              currentStep: 0,
              createdAt: "2026-12-17T10:00:00Z",
              updatedAt: "2026-12-17T10:00:00Z",
              simulationStartDate: "2018-01-15",
              timestampGenerator: "simulator.timestamps.FixedDeltaTimestampGenerator",
              timestampGeneratorKwargs: { days: 45 },
              label: "random simulation 1",
            }}
            isActive={false}
          />
        </ul>
      </MemoryRouter>,
    );

    expect(screen.getByText(/start=2018-01-15, interval=45d/)).toBeInTheDocument();
  });
});
