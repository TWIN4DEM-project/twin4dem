import axios from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createRandomSimulation } from "./hooks.ts";

vi.mock("axios");

const mockedAxiosPost = vi.mocked(axios.post);

const SAMPLE_RESPONSE = {
  id: 1,
  createdAt: "2026-12-17T10:00:00Z",
  updatedAt: "2026-12-17T10:00:00Z",
  status: "new",
  currentStep: 0,
  officeRetentionSensitivity: 5,
  socialInfluenceSusceptibility: 0.5,
  simulationStartDate: "2010-01-03",
  timestampGenerator: "simulator.timestamps.EaAssessmentTimestampGenerator",
  timestampGeneratorKwargs: null,
  stepCount: 3,
  params: [],
  label: "random simulation 1",
};

describe("createRandomSimulation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedAxiosPost.mockResolvedValue({ data: SAMPLE_RESPONSE });
  });

  it("posts JSON payload for schedule options", async () => {
    await createRandomSimulation({
      simulationStartDate: "2020-01-01",
      timestampGeneratorKwargs: { days: 30 },
    });

    expect(mockedAxiosPost).toHaveBeenCalledWith(
      "/api/v1/simulation/",
      {
        status: "new",
        simulationStartDate: "2020-01-01",
        timestampGeneratorKwargs: { days: 30 },
      },
      { withCredentials: true },
    );
  });

  it("posts multipart FormData without schedule options when a file is given", async () => {
    const file = new File(["zip"], "ea.zip", { type: "application/zip" });

    const sim = await createRandomSimulation({ file });

    expect(sim.stepCount).toBe(3);
    const [url, payload, config] = mockedAxiosPost.mock.calls[0];
    expect(url).toBe("/api/v1/simulation/");
    expect(payload).toBeInstanceOf(FormData);
    const form = payload as FormData;
    expect(form.get("status")).toBe("new");
    expect(form.get("file")).toBe(file);
    expect(form.has("simulationStartDate")).toBe(false);
    expect(form.has("timestampGeneratorKwargs")).toBe(false);
    expect(config).toEqual({ withCredentials: true });
  });
});
