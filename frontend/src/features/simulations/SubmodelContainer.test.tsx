import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SubmodelContainer } from "./SubmodelContainer.tsx";

vi.mock("@/features/executive/MinisterNetwork.tsx", () => ({
  MinisterNetwork: () => <div data-testid="minister-network" />,
}));

vi.mock("@/features/legislative/ParliamentBeeswarm.tsx", () => ({
  ParliamentBeeswarm: () => <div data-testid="parliament-beeswarm" />,
}));

vi.mock("@/features/court/CourtBeeswarm.tsx", () => ({
  CourtBeeswarm: () => <div data-testid="court-beeswarm" />,
}));

vi.mock("@/features/legend/Legend.tsx", () => ({
  Legend: () => <div data-testid="legend" />,
}));

describe("SubmodelContainer", () => {
  it("renders '-' for Step Time when simulationTimestamp is null", () => {
    render(
      <SubmodelContainer
        parties={[]}
        ministerVotes={[]}
        mpVotes={[]}
        courtVotes={[]}
        path={undefined}
        aggrandizementPassed={null}
        step={0}
        simulationTimestamp={null}
      />,
    );

    expect(screen.getByText(/Step Time:/).textContent).toBe("Step Time: -");
  });

  it("renders the UTC date next to Path when simulationTimestamp is provided", () => {
    render(
      <SubmodelContainer
        parties={[]}
        ministerVotes={[]}
        mpVotes={[]}
        courtVotes={[]}
        path="decree"
        aggrandizementPassed={true}
        step={1}
        simulationTimestamp="2018-05-01T23:30:00+00:00"
      />,
    );

    expect(screen.getByText(/Path:/).textContent).toBe("Path: decree");
    expect(screen.getByText(/Step Time:/).textContent).toBe("Step Time: 2018-05-01");
  });
});
