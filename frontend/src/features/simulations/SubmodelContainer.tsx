import { CourtBeeswarm, type JudgeVote } from "@/features/court/CourtBeeswarm.tsx";
import {
  MinisterNetwork,
  type MinisterVote,
} from "@/features/executive/MinisterNetwork.tsx";
import {
  type MemberVote,
  ParliamentBeeswarm,
} from "@/features/legislative/ParliamentBeeswarm.tsx";
import "./SubmodelContainer.scss";
import { Legend } from "@/features/legend/Legend.tsx";

interface SubmodelContainerProps {
  parties: string[];
  ministerVotes: MinisterVote[];
  mpVotes: MemberVote[];
  courtVotes: JudgeVote[];
  path: "legislative act" | "decree" | null | undefined;
  aggrandizementPassed: null | boolean;
  step: number;
  simulationTimestamp?: string | null;
}

function formatUtcDate(timestamp?: string | null): string {
  if (!timestamp) return "-";
  const parsed = new Date(timestamp);
  if (Number.isNaN(parsed.getTime())) return "-";
  return parsed.toISOString().slice(0, 10);
}

export function SubmodelContainer({
  parties,
  ministerVotes,
  mpVotes,
  courtVotes,
  path,
  aggrandizementPassed,
  step,
  simulationTimestamp,
}: SubmodelContainerProps) {
  return (
    <>
      <div className="votingOutcome">
        <div>
          Path: <strong>{path ?? "-"}</strong>
        </div>
        <div>
          Step Time: <strong>{formatUtcDate(simulationTimestamp)}</strong>
        </div>
        <div>
          Voting Outcome:{" "}
          <strong>
            {aggrandizementPassed === null
              ? "-"
              : `Aggrandisement ${aggrandizementPassed ? "Passed" : "Failed"}`}
          </strong>
        </div>
      </div>
      <Legend parties={parties} min_influence_radius={10} max_influence_radius={20} />
      <div className="submodelContainer">
        <MinisterNetwork
          ministerVotes={ministerVotes}
          isActive={path !== undefined}
          path={path}
          step={step}
        />
        <div className="rightPanel">
          <ParliamentBeeswarm
            memberVotes={mpVotes}
            isActive={path === "legislative act"}
            step={step}
          />
          <CourtBeeswarm
            courtVotes={courtVotes}
            isActive={path === "decree"}
            step={step}
          />
        </div>
      </div>
    </>
  );
}
