import axios from "axios";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import type { CreateSimulationOptions } from "./hooks.ts";
import "./NewSimulationButton.scss";

const DEFAULT_START_YEARS_AGO = 10;
const DEFAULT_STEP_INTERVAL_DAYS = 90;
const ISO_DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;
const GENERIC_ERROR_MESSAGE = "Failed to create simulation. Please try again.";

type CreationMode = "schedule" | "archive";

export type NewSimulationButtonProps = {
  onCreate: (options?: CreateSimulationOptions) => Promise<void>;
  defaultStartDate?: string;
  defaultIntervalDays?: number;
};

export function getDefaultSimulationStartDate(now = new Date()): string {
  const target = new Date(
    Date.UTC(
      now.getUTCFullYear() - DEFAULT_START_YEARS_AGO,
      now.getUTCMonth(),
      now.getUTCDate(),
    ),
  );
  if (target.getUTCMonth() !== now.getUTCMonth()) {
    target.setUTCDate(0);
  }
  return target.toISOString().slice(0, 10);
}

function formatCreateError(err: unknown): string {
  if (!axios.isAxiosError(err)) {
    return GENERIC_ERROR_MESSAGE;
  }
  const fileError = err.response?.data?.file;
  if (Array.isArray(fileError) && typeof fileError[0] === "string") {
    return fileError[0];
  }
  if (typeof fileError === "string") {
    return fileError;
  }
  return GENERIC_ERROR_MESSAGE;
}

export function NewSimulationButton({
  onCreate,
  defaultStartDate,
  defaultIntervalDays = DEFAULT_STEP_INTERVAL_DAYS,
}: NewSimulationButtonProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const startDateId = useId();
  const intervalId = useId();
  const archiveId = useId();

  const [isOpen, setIsOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [mode, setMode] = useState<CreationMode>("schedule");
  const [startDate, setStartDate] = useState(
    () => defaultStartDate ?? getDefaultSimulationStartDate(),
  );
  const [intervalDays, setIntervalDays] = useState(() => String(defaultIntervalDays));
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    }

    function handlePointerDown(event: MouseEvent) {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, [isOpen]);

  function handleToggle() {
    setError(null);
    if (!isOpen) {
      setMode("schedule");
      setStartDate(defaultStartDate ?? getDefaultSimulationStartDate());
      setIntervalDays(String(defaultIntervalDays));
      setSelectedFile(null);
    }
    setIsOpen((prev) => !prev);
  }

  function handleModeChange(nextMode: CreationMode) {
    setError(null);
    setMode(nextMode);
  }

  async function handleDefaultCreate() {
    setError(null);
    setIsOpen(false);
    setIsSubmitting(true);
    try {
      await onCreate();
    } catch {
      setError(GENERIC_ERROR_MESSAGE);
    } finally {
      setIsSubmitting(false);
    }
  }

  function validateScheduleOptions(): CreateSimulationOptions | null {
    if (!ISO_DATE_PATTERN.test(startDate)) {
      setError("Please select a valid start date.");
      return null;
    }
    const parsedInterval = Number(intervalDays);
    if (!Number.isInteger(parsedInterval) || parsedInterval < 1) {
      setError("Step interval must be a whole number of at least 1 day.");
      return null;
    }
    return {
      simulationStartDate: startDate,
      timestampGeneratorKwargs: { days: parsedInterval },
    };
  }

  function validateArchiveOptions(): CreateSimulationOptions | null {
    if (!selectedFile) {
      setError("Please select a .zip archive to upload.");
      return null;
    }
    return { file: selectedFile };
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const options =
      mode === "archive" ? validateArchiveOptions() : validateScheduleOptions();
    if (!options) {
      return;
    }

    setIsSubmitting(true);
    try {
      await onCreate(options);
      setIsOpen(false);
    } catch (err) {
      setError(formatCreateError(err));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="newSimulationControl" ref={containerRef}>
      <div className="newSimulationSplitButton">
        <button
          className="button button--outline newSimulationPrimary"
          type="button"
          onClick={handleDefaultCreate}
          disabled={isSubmitting}
        >
          New Simulation
        </button>
        <button
          className="button button--outline newSimulationToggle"
          type="button"
          aria-label="Configure new simulation"
          aria-expanded={isOpen}
          aria-haspopup="dialog"
          onClick={handleToggle}
          disabled={isSubmitting}
        >
          <svg
            aria-hidden="true"
            width="12"
            height="12"
            viewBox="0 0 12 12"
            fill="none"
          >
            <path
              d="M3 4.5L6 7.5L9 4.5"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </div>

      {isOpen && (
        <div
          className="newSimulationPopover"
          role="dialog"
          aria-label="New simulation options"
        >
          <form className="newSimulationForm" onSubmit={handleSubmit} noValidate>
            <div
              className="newSimulationModeTabs"
              role="tablist"
              aria-label="Simulation configuration mode"
            >
              <button
                type="button"
                role="tab"
                aria-selected={mode === "schedule"}
                className={`newSimulationModeTab ${mode === "schedule" ? "is-active" : ""}`}
                onClick={() => handleModeChange("schedule")}
                disabled={isSubmitting}
              >
                Schedule
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "archive"}
                className={`newSimulationModeTab ${mode === "archive" ? "is-active" : ""}`}
                onClick={() => handleModeChange("archive")}
                disabled={isSubmitting}
              >
                EA Archive (.zip)
              </button>
            </div>

            {mode === "schedule" ? (
              <div role="tabpanel" className="newSimulationTabPanel">
                <div className="newSimulationField">
                  <label htmlFor={startDateId}>Start date</label>
                  <input
                    id={startDateId}
                    type="date"
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                    disabled={isSubmitting}
                    required
                  />
                </div>

                <div className="newSimulationField">
                  <label htmlFor={intervalId}>Step interval (days)</label>
                  <input
                    id={intervalId}
                    type="number"
                    min={1}
                    step={1}
                    value={intervalDays}
                    onChange={(e) => setIntervalDays(e.target.value)}
                    disabled={isSubmitting}
                    required
                  />
                </div>
              </div>
            ) : (
              <div role="tabpanel" className="newSimulationTabPanel">
                <div className="newSimulationField">
                  <label htmlFor={archiveId}>EA archive (.zip)</label>
                  <input
                    id={archiveId}
                    type="file"
                    accept=".zip,application/zip"
                    onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                    disabled={isSubmitting}
                  />
                </div>
              </div>
            )}

            {error && (
              <p className="newSimulationError" role="alert">
                {error}
              </p>
            )}

            <button
              type="submit"
              className="button button--primary newSimulationStart"
              disabled={isSubmitting}
            >
              <svg
                aria-hidden="true"
                width="12"
                height="12"
                viewBox="0 0 12 12"
                fill="currentColor"
              >
                <polygon points="3,2 10,6 3,10" />
              </svg>
              <span>{isSubmitting ? "Starting..." : "Start"}</span>
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
