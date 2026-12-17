import axios from "axios";
import { useFetch } from "@/hooks/fetch.ts";
import {
  type Simulation,
  type SimulationList,
  SimulationListSchema,
  SimulationSchema,
} from "@/types/simulation";

export type CreateSimulationOptions = {
  simulationStartDate?: string;
  timestampGenerator?: string;
  timestampGeneratorKwargs?: { days: number } | null;
};

export function useSimulations() {
  return useFetch<SimulationList>({
    url: "/api/v1/simulation",
    method: "GET",
    schema: SimulationListSchema,
    initialValue: [],
  });
}

export function useSimulation(
  simulationId: number | undefined,
  withHistoricVotes = false,
) {
  const urlParams = withHistoricVotes ? `?withHistoricVotes=${withHistoricVotes}` : "";
  const url = simulationId ? `/api/v1/simulation/${simulationId}/${urlParams}` : null;
  return useFetch<Simulation>({ url, schema: SimulationSchema, method: "GET" });
}

export async function createRandomSimulation(options?: CreateSimulationOptions) {
  const response = await axios.post(
    "/api/v1/simulation/",
    { status: "new", ...options },
    {
      withCredentials: true,
    },
  );
  return await SimulationSchema.parseAsync(response.data);
}
