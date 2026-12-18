import { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router";
import { z } from "zod";
import type { JudgeVote } from "@/features/court/CourtBeeswarm.tsx";
import type { MinisterVote } from "@/features/executive/MinisterNetwork.tsx";
import type { MemberVote } from "@/features/legislative/ParliamentBeeswarm.tsx";
import { useSimulation } from "@/features/simulations/hooks.ts";
import SimulationTabbedContainer from "@/features/simulations/SimulationTabbedContainer.tsx";
import { renderNewlines } from "@/features/simulations/utils.ts";
import { useWebSocketStream } from "@/hooks/websocket.ts";
import { type SimulationState, SimulationStateSchema } from "@/types/state.ts";

import "./SimulationDetails.scss";

const SimulationIdParamSchema = z.coerce.number().int().positive();

type SimulationDetailsState = {
  stepNo: number;
  simulationTimestamp: string | null;
  ministerVotes: MinisterVote[];
  mpVotes: MemberVote[];
  courtVotes: JudgeVote[];
  path: "legislative act" | "decree" | null | undefined;
  aggrandisementPassed: boolean | null;
};

type SimulationDetailsStatePartialType = Partial<SimulationDetailsState>;

type SimulationDetailsParams = {
  updateSimulationStep: (simulationId: number, newStep: number) => void;
};

export function SimulationDetails({ updateSimulationStep }: SimulationDetailsParams) {
  // parameters
  const { simulationId } = useParams();

  // load data
  const parsed = SimulationIdParamSchema.safeParse(simulationId);
  const simulationIdNo = parsed.success ? parsed.data : undefined;
  const { data, refetch } = useSimulation(simulationIdNo, true);

  // refs for background state
  const cabinet = useRef(data?.params.find((p) => p.type === "cabinet")?.cabinet);
  const ministers = useRef(cabinet.current?.ministers ?? []);
  const parliament = useRef(
    data?.params.find((p) => p.type === "parliament")?.parliament,
  );
  const membersOfParliament = useRef(parliament.current?.members ?? []);
  const court = useRef(data?.params.find((p) => p.type === "court")?.court);
  const judges = useRef(court.current?.judges ?? []);

  // refs for websocket handling
  const queueRef = useRef<SimulationState[]>([]);
  const processingRef = useRef(false);
  const refetchRef = useRef(refetch);
  refetchRef.current = refetch;

  // parties derived from resolved simulation params
  const parties = useMemo<string[]>(() => {
    if (!data) return [];

    const partyLabels = data.params.flatMap((param) => {
      switch (param.type) {
        case "cabinet":
          return param.cabinet.ministers.map((m) => m.partyLabel);
        case "parliament":
          return param.parliament.members.map((m) => m.partyLabel);
        case "court":
          return param.court.judges.map((j) => j.partyLabel);
        default:
          return [];
      }
    });

    return Array.from(new Set(partyLabels)).sort();
  }, [data]);

  // simulation state
  const [simulationState, setSimulationState] = useState<SimulationDetailsState>({
    stepNo: 0,
    simulationTimestamp: null,
    ministerVotes: [],
    mpVotes: [],
    courtVotes: [],
    path: undefined,
    aggrandisementPassed: null,
  });
  const {
    stepNo,
    simulationTimestamp,
    path,
    ministerVotes,
    mpVotes,
    courtVotes,
    aggrandisementPassed,
  } = simulationState;

  // websocket
  const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = simulationIdNo
    ? `${wsProtocol}//${window.location.host}/ws/simulation/${simulationIdNo}/`
    : null;
  const { send, stream } = useWebSocketStream<SimulationState>(wsUrl);

  // initial data loading
  // biome-ignore lint/correctness/useExhaustiveDependencies: the missing dependency is defined within the effect
  useEffect(() => {
    // cabinet and ministers
    cabinet.current = data?.params.find((p) => p.type === "cabinet")?.cabinet;
    ministers.current = cabinet.current?.ministers ?? [];

    // parliament and members
    parliament.current = data?.params.find((p) => p.type === "parliament")?.parliament;
    membersOfParliament.current = parliament.current?.members ?? [];

    // court and judges
    court.current = data?.params.find((p) => p.type === "court")?.court;
    judges.current = court.current?.judges ?? [];

    // set simulation data
    if (data && simulationIdNo) {
      const myData = {
        stepNo: data.currentStep,
        simulationId: simulationIdNo,
        simulationTimestamp: data.simulationTimestamp ?? null,
        results: data.results || [],
      } as SimulationState;

      handleSimulationStep(myData);
    }
  }, [data]);

  // handle one simulation step
  const handleSimulationStep = (data: SimulationState) => {
    const newSimulationState: SimulationDetailsStatePartialType = {
      simulationTimestamp: data.simulationTimestamp ?? null,
    };

    // calculate cabinet data
    const cabinet = data.results.find((r) => r.type === "cabinet");
    if (cabinet) {
      newSimulationState.ministerVotes = ministers.current.map((m) => {
        const raw = cabinet.votes?.[m.id] ?? null; // 0 | 1 | null
        const vote = raw === 1 ? true : raw === 0 ? false : null; // boolean | null
        return { minister: m, vote };
      });
      newSimulationState.path = cabinet.path;
      newSimulationState.stepNo = data.stepNo;
    } else {
      newSimulationState.ministerVotes = ministers.current.map((m) => ({
        minister: m,
        vote: null,
      }));
      newSimulationState.path = undefined;
      newSimulationState.stepNo = data.stepNo;
    }

    // calculate parliament data
    const parliament = data.results.find((r) => r.type === "parliament");
    if (parliament) {
      newSimulationState.mpVotes = membersOfParliament.current.map((m) => {
        const raw = parliament.votes?.[m.id] ?? null; // 0 | 1 | null
        const vote = raw === 1 ? true : raw === 0 ? false : null; // boolean | null
        return { mp: m, vote };
      });
    } else {
      newSimulationState.mpVotes = membersOfParliament.current.map((m) => ({
        mp: m,
        vote: null,
      }));
    }

    // calculate court data
    const court = data.results.find((r) => r.type === "court");
    if (court) {
      newSimulationState.courtVotes = judges.current.map((j) => {
        const raw = court.votes?.[j.id] ?? null; // 0 | 1 | null
        const vote = raw === 1 ? true : raw === 0 ? false : null; // boolean | null
        return { judge: j, vote };
      });
    } else {
      newSimulationState.courtVotes = judges.current.map((j) => ({
        judge: j,
        vote: null,
      }));
    }

    // find aggrandisement state
    if (!cabinet) {
      newSimulationState.aggrandisementPassed = null;
    } else if (!cabinet.approved) {
      newSimulationState.aggrandisementPassed = false;
    } else if (cabinet.path === "legislative act") {
      newSimulationState.aggrandisementPassed = parliament?.approved ?? null;
    } else if (cabinet.path === "decree") {
      newSimulationState.aggrandisementPassed = court?.approved ?? null;
    } else {
      newSimulationState.aggrandisementPassed = null;
    }

    setSimulationState((prevSimulationState) => {
      return { ...prevSimulationState, ...newSimulationState };
    });

    // if the step number changed, update
    if (
      newSimulationState.stepNo &&
      newSimulationState.stepNo !== simulationState.stepNo
    ) {
      if (typeof simulationIdNo !== "undefined") {
        updateSimulationStep(simulationIdNo, newSimulationState.stepNo);
      }
    }
  };

  // process the async queue
  const processQueue = async () => {
    if (processingRef.current) return;
    processingRef.current = true;
    let processedStep = false;

    while (queueRef.current.length > 0) {
      const value = queueRef.current.shift();
      if (value === null || typeof value === "undefined") {
        continue;
      }
      const res = await SimulationStateSchema.safeParseAsync(value);
      if (!res.success) continue;

      handleSimulationStep(res.data);
      processedStep = true;
    }

    processingRef.current = false;
    if (processedStep) {
      refetchRef.current();
    }
  };

  // websocket effect
  // biome-ignore lint/correctness/useExhaustiveDependencies: processQueue changes on every rerender and shouldn't be added as a dependency
  useEffect(() => {
    // used to invalidate websocket listening on rerender
    let cancelled = false;

    // listen for messages
    (async () => {
      for await (const msg of stream) {
        if (cancelled) continue;

        queueRef.current.push(msg);
        await processQueue();
      }
    })();

    // cancel websocket listening on re-render
    return () => {
      cancelled = true;
    };
  }, [stream]);

  const hasFixedStepLimit = data?.stepCount != null;
  const isAtFinalStep = hasFixedStepLimit && stepNo >= (data?.stepCount ?? 0);

  return (
    <div className="simulationDetails">
      <div className="simulationToolbar simulationDetailsToolbar">
        <h3 className="simulationDetailsTitle">{renderNewlines(data?.label || "")}</h3>
        <button
          type="button"
          className={`button button--outline`}
          onClick={() => send({ action: "step" })}
          disabled={isAtFinalStep}
          aria-label={`Step ${stepNo + 1}`}
          title={
            isAtFinalStep
              ? "Last simulation step reached"
              : `Proceed to step ${stepNo + 1} of the simulation`
          }
        >
          &#x23ED; Next Step ({`${stepNo + 1}`})
        </button>
      </div>

      <div className="simulationInfoCard">
        <div className="executiveContainer">
          <h4>Executive Sub-model - {cabinet.current?.label || "unknown"}</h4>
          <div className="executiveContainerHeader">
            <p>
              The cabinet was configured with an overall probability of&nbsp;
              <b>{cabinet.current?.probabilityFor}</b> to vote pro-aggrandisement.
            </p>
            {data && (
              <p className="simulationScheduleMeta">
                Start date: <b>{data.simulationStartDate}</b> &middot;{" "}
                {data.stepCount != null ? (
                  <>
                    Steps:{" "}
                    <b>
                      {stepNo} / {data.stepCount}
                    </b>
                  </>
                ) : (
                  <>
                    Step interval: <b>{data.timestampGeneratorKwargs?.days ?? 90}</b>{" "}
                    days
                  </>
                )}
              </p>
            )}
          </div>
        </div>
      </div>

      <SimulationTabbedContainer
        simulationId={simulationIdNo}
        parties={parties}
        ministerVotes={ministerVotes}
        mpVotes={mpVotes}
        courtVotes={courtVotes}
        aggrandizementPassed={aggrandisementPassed}
        path={path}
        stepNo={stepNo}
        simulationTimestamp={simulationTimestamp}
      />
    </div>
  );
}
