import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-client";
import { rewriteApi } from "@/lib/api/rewrite";
import { Changes, RewritePaperView, UploadStep } from "./rewrite-paper-view";

const navigation = vi.hoisted(() => ({
  router: { push: vi.fn(), replace: vi.fn() },
  params: new URLSearchParams("job=gone"),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => navigation.router,
  useSearchParams: () => navigation.params,
}));

it("forgets a saved job the server no longer has", async () => {
  window.localStorage.setItem("hsai-last-rewrite-job", "gone");
  const get = vi.spyOn(rewriteApi, "get").mockRejectedValue(new ApiError(404, "Rewrite job not found"));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RewritePaperView />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(navigation.router.replace).toHaveBeenCalledWith("/rewrite?new=1"));
  expect(window.localStorage.getItem("hsai-last-rewrite-job")).toBeNull();
  get.mockRestore();
});

it("submits pasted text with independent profile, language, style and intensity controls", async () => {
  const submit = vi.spyOn(rewriteApi, "create").mockRejectedValueOnce(new Error("Unavailable"));
  render(<UploadStep onCreated={vi.fn()} />);
  const start = screen.getByTestId("rewrite-start");
  expect(start).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Paste text"), { target: { value: "The sample weighed 3 mg." } });
  expect(screen.getByTestId("rewrite-dropzone")).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Writing profile"), { target: { value: "scientific" } });
  fireEvent.change(screen.getByLabelText("Language"), { target: { value: "en-GB" } });
  fireEvent.click(screen.getByRole("radio", { name: /Academic/ }));
  fireEvent.click(start);
  await waitFor(() => expect(start).toBeEnabled());
  expect(submit).toHaveBeenCalledWith("The sample weighed 3 mg.", "standard", "academic", "scientific", "en-GB");
  submit.mockRestore();
});

it("marks inserted wording without modifying the draft or rendering document HTML", () => {
  const draft = "We measured 3 mg.\n\n<img> [1]";
  const { container } = render(<Changes original="We recorded 3 mg. [1]" draft={draft} />);
  expect(container.textContent).toBe(draft);
  expect(container.querySelector("mark")).toHaveTextContent("measured");
  expect(container.querySelector("img")).toBeNull();
});
