import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SimulationListComponent } from "./SimulationListComponent.tsx";

const navigateMock = vi.fn();
const createRandomSimulationMock = vi.fn();

vi.mock("react-router", async () => {
  const actual = await vi.importActual<typeof import("react-router")>("react-router");
  return {
    ...actual,
    useNavigate: () => navigateMock,
    useParams: () => ({}),
  };
});

vi.mock("./hooks.ts", () => ({
  createRandomSimulation: (...args: unknown[]) => createRandomSimulationMock(...args),
}));

describe("SimulationListComponent", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    createRandomSimulationMock.mockResolvedValue({ id: 7 });
  });

  it("renders NewSimulationButton and creates a simulation with defaults", async () => {
    const user = userEvent.setup();
    const refetch = vi.fn();
    render(
      <MemoryRouter>
        <SimulationListComponent data={[]} loading={false} refetch={refetch} />
      </MemoryRouter>,
    );

    await user.click(screen.getByRole("button", { name: "New Simulation" }));

    expect(createRandomSimulationMock).toHaveBeenCalledWith(undefined);
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(navigateMock).toHaveBeenCalledWith("/simulations/7");
  });

  it("forwards custom start date and interval from the popup to the API", async () => {
    const user = userEvent.setup();
    const refetch = vi.fn();
    render(
      <MemoryRouter>
        <SimulationListComponent data={[]} loading={false} refetch={refetch} />
      </MemoryRouter>,
    );

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    const dateInput = screen.getByLabelText("Start date");
    const intervalInput = screen.getByLabelText("Step interval (days)");
    await user.clear(dateInput);
    await user.type(dateInput, "2019-04-01");
    await user.clear(intervalInput);
    await user.type(intervalInput, "60");
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(createRandomSimulationMock).toHaveBeenCalledWith({
      simulationStartDate: "2019-04-01",
      timestampGeneratorKwargs: { days: 60 },
    });
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(navigateMock).toHaveBeenCalledWith("/simulations/7");
  });

  it("forwards an uploaded EA archive from the popup to the API", async () => {
    const user = userEvent.setup();
    const refetch = vi.fn();
    const file = new File(["zip"], "fr.zip", { type: "application/zip" });
    render(
      <MemoryRouter>
        <SimulationListComponent data={[]} loading={false} refetch={refetch} />
      </MemoryRouter>,
    );

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    await user.click(screen.getByRole("tab", { name: "EA Archive (.zip)" }));
    await user.upload(screen.getByLabelText("EA archive (.zip)"), file);
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(createRandomSimulationMock).toHaveBeenCalledWith({ file });
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(navigateMock).toHaveBeenCalledWith("/simulations/7");
  });
});
