import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getDefaultSimulationStartDate,
  NewSimulationButton,
} from "./NewSimulationButton.tsx";

describe("getDefaultSimulationStartDate", () => {
  it("returns the UTC date ten years prior to the given date", () => {
    const today = new Date("2026-12-17T23:30:00Z");

    expect(getDefaultSimulationStartDate(today)).toBe("2016-12-17");
  });

  it("clamps leap day to February 28 ten years earlier", () => {
    const leapDay = new Date("2024-02-29T10:00:00Z");

    expect(getDefaultSimulationStartDate(leapDay)).toBe("2014-02-28");
  });
});

describe("NewSimulationButton", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date("2026-12-17T12:00:00Z"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders the primary button and collapsed dropdown toggle", () => {
    render(<NewSimulationButton onCreate={vi.fn()} />);

    expect(screen.getByRole("button", { name: "New Simulation" })).toBeInTheDocument();
    const toggle = screen.getByRole("button", {
      name: "Configure new simulation",
    });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("creates a simulation with defaults when clicking the primary button", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const onCreate = vi.fn().mockResolvedValue(undefined);
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "New Simulation" }));

    expect(onCreate).toHaveBeenCalledTimes(1);
    expect(onCreate).toHaveBeenCalledWith();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens the popup with default start date and 90-day step interval", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<NewSimulationButton onCreate={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByLabelText("Start date")).toHaveValue("2016-12-17");
    expect(screen.getByLabelText("Step interval (days)")).toHaveValue(90);
  });

  it("closes the popup when pressing Escape or clicking outside", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(
      <div>
        <NewSimulationButton onCreate={vi.fn()} />
        <button type="button">Outside target</button>
      </div>,
    );
    const toggle = screen.getByRole("button", {
      name: "Configure new simulation",
    });

    await user.click(toggle);
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(toggle);
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Outside target" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("submits custom start date and step interval and closes the popup", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const onCreate = vi.fn().mockResolvedValue(undefined);
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    const dateInput = screen.getByLabelText("Start date");
    const intervalInput = screen.getByLabelText("Step interval (days)");
    await user.clear(dateInput);
    await user.type(dateInput, "2020-05-15");
    await user.clear(intervalInput);
    await user.type(intervalInput, "30");
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(onCreate).toHaveBeenCalledTimes(1);
    expect(onCreate).toHaveBeenCalledWith({
      simulationStartDate: "2020-05-15",
      timestampGeneratorKwargs: { days: 30 },
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows a validation error and skips creation when interval is invalid", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const onCreate = vi.fn();
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    const intervalInput = screen.getByLabelText("Step interval (days)");
    await user.clear(intervalInput);
    await user.type(intervalInput, "0");
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(onCreate).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Step interval must be a whole number of at least 1 day.",
    );
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("shows a validation error when start date is cleared", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const onCreate = vi.fn();
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    await user.clear(screen.getByLabelText("Start date"));
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(onCreate).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Please select a valid start date.",
    );
  });

  it("disables actions while submitting and surfaces API errors", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    let rejectRequest: (err: Error) => void = () => {};
    const onCreate = vi.fn(
      () =>
        new Promise<void>((_resolve, reject) => {
          rejectRequest = reject;
        }),
    );
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(screen.getByRole("button", { name: "Starting..." })).toBeDisabled();
    expect(screen.getByRole("button", { name: "New Simulation" })).toBeDisabled();

    rejectRequest(new Error("Network failure"));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Failed to create simulation. Please try again.",
    );
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
  });

  it("toggles to EA Archive mode, hides schedule fields, and discards their values on upload", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const onCreate = vi.fn().mockResolvedValue(undefined);
    const file = new File(["zip"], "fr.zip", { type: "application/zip" });
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    await user.clear(screen.getByLabelText("Start date"));
    await user.type(screen.getByLabelText("Start date"), "2022-01-01");
    await user.clear(screen.getByLabelText("Step interval (days)"));
    await user.type(screen.getByLabelText("Step interval (days)"), "15");

    await user.click(screen.getByRole("tab", { name: "EA Archive (.zip)" }));
    expect(screen.queryByLabelText("Start date")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Step interval (days)")).not.toBeInTheDocument();

    const fileInput = screen.getByLabelText("EA archive (.zip)");
    await user.upload(fileInput, file);
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(onCreate).toHaveBeenCalledTimes(1);
    expect(onCreate).toHaveBeenCalledWith({ file });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows a validation error when submitting EA Archive mode without a file", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const onCreate = vi.fn();
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    await user.click(screen.getByRole("tab", { name: "EA Archive (.zip)" }));
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(onCreate).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Please select a .zip archive to upload.",
    );
  });

  it("surfaces server file validation errors from the API response", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const axiosErr = new AxiosError("Bad Request", "400", undefined, undefined, {
      data: { file: ["Uploaded file is not a valid zip archive."] },
      status: 400,
      statusText: "Bad Request",
      headers: {},
      config: {} as never,
    });
    const onCreate = vi.fn().mockRejectedValue(axiosErr);
    const file = new File(["bad"], "bad.zip", { type: "application/zip" });
    render(<NewSimulationButton onCreate={onCreate} />);

    await user.click(screen.getByRole("button", { name: "Configure new simulation" }));
    await user.click(screen.getByRole("tab", { name: "EA Archive (.zip)" }));
    await user.upload(screen.getByLabelText("EA archive (.zip)"), file);
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Uploaded file is not a valid zip archive.",
    );
  });
});
