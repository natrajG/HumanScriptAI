import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { SourceNotebook } from "./source-notebook";
import { ResearchGraph } from "./research-graph";

const message = {
  id: "answer", thread_id: "chat", question: "What was measured?", note_ids: [],
  claims: [{ text: "Participation.", evidence: {
    title: "Study A", source_id: "a", text: "Reported participation.", page: 2, index: 1, document_id: "pdf",
  } }],
};
const createSet = vi.fn();
const ask = vi.fn();
const saveNote = vi.fn();
const appendBrief = vi.fn();
const similar = vi.fn();
vi.mock("@/lib/api/projects", () => ({ useSections: () => ({ data: [{ id: "chapter", title: "Methods" }] }) }));
vi.mock("@/lib/api/research", () => ({
  useSources: () => ({ data: [
    { id: "a", title: "Study A", authors: [], included: true },
    { id: "b", title: "Study B", authors: [], abstract: "Measured outcomes", included: true },
    { id: "c", title: "Excluded", included: false },
  ] }),
  useDocuments: () => ({ data: [{ id: "pdf", status: "ready", purpose: "evidence", content_type: "application/pdf" }] }),
  researchApi: {
    similar: (...args: unknown[]) => similar(...args),
    notebook: async () => ({
      sets: [{ id: "saved", name: "Archive", source_ids: ["a"], kind: "collection" },
        ...createSet.mock.calls.map(([, body]) => ({ ...body, id: "chat" }))],
      notes: saveNote.mock.calls.length ? [message] : [],
    }),
    createSet: (...args: unknown[]) => createSet(...args),
    thread: async () => ask.mock.calls.length ? [message] : [],
    ask: (...args: unknown[]) => ask(...args),
    saveNote: (...args: unknown[]) => saveNote(...args),
    appendBrief: (...args: unknown[]) => appendBrief(...args),
  },
}));

it("inspects graph nodes and starts a chat only with the reviewed cluster selection", async () => {
  const user = userEvent.setup();
  similar.mockResolvedValueOnce([{ source_id: "b", similarity: 0.81 }]);
  createSet.mockImplementation(async (_, body) => ({ ...body, id: "chat" }));
  const choose = vi.fn();
  const client = new QueryClient();
  const view = render(<QueryClientProvider client={client}>
    <ResearchGraph projectId="p" canEdit onChoose={choose} />
  </QueryClientProvider>);
  await user.click(await screen.findByLabelText("Inspect 2: Study B"));
  expect(similar).toHaveBeenCalledWith("p", "a");
  expect(screen.getByText("Measured outcomes")).toBeVisible();
  expect(screen.getByText(/Similarity 0.810/)).toBeVisible();
  await user.click(screen.getByText("Select this cluster"));
  await user.click(screen.getByLabelText("Select Study A"));
  await user.click(screen.getByText("Use in source chat (1/10)"));
  expect(choose).toHaveBeenCalledWith(["b"]);
  view.rerender(<QueryClientProvider client={client}>
    <SourceNotebook projectId="p" canEdit initialSelection={choose.mock.calls[0][0]} />
  </QueryClientProvider>);
  await user.type(await screen.findByLabelText("Collection or conversation name"), "Outcomes");
  await user.click(screen.getByText("Start chat"));
  expect(createSet).toHaveBeenCalledWith("p", { name: "Outcomes", kind: "thread", source_ids: ["b"] });
  await screen.findByText("Fixed chat sources: Study B");
  createSet.mockClear();
});

it("keeps the list usable without graph data and hides chat actions for viewers", async () => {
  const user = userEvent.setup();
  similar.mockRejectedValueOnce(new Error("Unavailable"));
  render(<QueryClientProvider client={new QueryClient()}>
    <ResearchGraph projectId="p" canEdit={false} onChoose={vi.fn()} />
  </QueryClientProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("Similarity unavailable");
  await user.click(screen.getByRole("button", { name: /Study B/ }));
  expect(screen.getByText("Measured outcomes")).toBeVisible();
  expect(screen.queryByText(/Use in source chat|Excluded/)).not.toBeInTheDocument();
});

it("keeps the conversation selection fixed and sends only explicitly saved and selected notes", async () => {
  const user = userEvent.setup();
  createSet.mockImplementation(async (_, body) => ({ ...body, id: "chat" }));
  ask.mockResolvedValue(message);
  render(<QueryClientProvider client={new QueryClient()}><SourceNotebook projectId="p" canEdit /></QueryClientProvider>);
  const start = await screen.findByText("Start chat");
  expect(start).toBeDisabled();
  expect(screen.queryByText(/Excluded/)).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("Load collection"), "saved");
  await user.click(start);
  expect(createSet).toHaveBeenCalledWith("p", { name: "Archive", kind: "thread", source_ids: ["a"] });
  await user.click(screen.getByLabelText(/Study B/));
  expect(await screen.findByText("Fixed chat sources: Study A")).toBeInTheDocument();
  await user.type(screen.getByLabelText("Question"), message.question);
  await user.click(screen.getByText("Send"));
  expect(ask).toHaveBeenCalledWith("p", "chat", { mode: "ask", question: message.question, note_ids: [] });
  await user.click(await screen.findByText(/Passage 2/));
  expect(screen.getByText("Reported participation.")).toBeVisible();
  expect(screen.getByText(/Read PDF/)).toBeVisible();
  await user.click(screen.getByText("Save answer to notes"));
  await user.selectOptions(screen.getByLabelText("Destination section"), "chapter");
  expect(screen.getByText(/Append selected notes/)).toBeDisabled();
  await user.click(await screen.findByLabelText(/Select note:/));
  await user.click(screen.getByText(/Append selected notes/));
  await waitFor(() => expect(appendBrief).toHaveBeenCalledWith("p", "chapter", ["answer"]));
});
