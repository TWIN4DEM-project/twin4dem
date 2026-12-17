import axios from "axios";
import { useFetch } from "@/hooks/fetch.ts";
import {
  type Simulation,
  type SimulationList,
  SimulationListSchema,
  SimulationSchema,
} from "@/types/simulation";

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

export async function createRandomSimulation() {
  const response = await axios.post(
    "/api/v1/simulation/",
    { status: "new" },
    {
      withCredentials: true,
    },
  );
  return await SimulationSchema.parseAsync(response.data);
}

export async function createSimulationFromBatch(formData: FormData) {
  const response = await axios.post("/api/v1/simulation/", formData, {
    withCredentials: true,
  });
  return await SimulationSchema.parseAsync(response.data);
}
