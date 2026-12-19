import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Badge, Bars, Conf, Empty, fmt, Tabs } from "./components/ui";
import { api, qs } from "./api";
import App from "./App";

describe("ui components", () => {
  it("badge picks a tone from status", () => {
    render(<Badge v="pending_review" />);
    const el = screen.getByText("pending review");
    expect(el.className).toContain("warn");
  });
  it("confidence badge thresholds", () => {
    render(<><Conf v={0.94} /><Conf v={0.3} /></>);
    expect(screen.getByText("94%").className).toContain("ok");
    expect(screen.getByText("30%").className).toContain("bad");
  });
  it("bars render unavailable values as a dash, never zero", () => {
    render(<Bars items={[{ label: "Biology", value: 72.5 }, { label: "Physics", value: null }]} />);
    expect(screen.getByText("72.5%")).toBeTruthy();
    expect(screen.getByText("—")).toBeTruthy();
  });
  it("tabs switch", () => {
    const fn = vi.fn();
    render(<Tabs tabs={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} value="a" onChange={fn} />);
    fireEvent.click(screen.getByText("B"));
    expect(fn).toHaveBeenCalledWith("b");
  });
  it("empty state", () => {
    render(<Empty title="No data yet" />);
    expect(screen.getByText("No data yet")).toBeTruthy();
  });
  it("formatters", () => {
    expect(fmt.params(1_540_000_000)).toBe("1.54B");
    expect(fmt.pct(null)).toBe("—");
    expect(qs({ a: 1, b: "", c: undefined, d: false })).toBe("?a=1&d=false");
  });
});

describe("api client", () => {
  it("sends the CSRF header and surfaces server errors", async () => {
    const calls: any[] = [];
    globalThis.fetch = vi.fn(async (url: any, init: any) => {
      calls.push(init);
      return new Response(JSON.stringify({ detail: "Cannot publish an empty benchmark" }), { status: 400 });
    }) as any;
    await expect(api.post("/api/benchmarks/versions/x/publish")).rejects.toThrow("Cannot publish an empty benchmark");
    expect(calls[0].headers["X-Eval-Client"]).toBe("1");
  });
});

describe("app shell", () => {
  it("renders the platform and education navigation groups", () => {
    globalThis.fetch = vi.fn(async () => new Response("[]", { status: 200 })) as any;
    render(<MemoryRouter initialEntries={["/history"]}><App /></MemoryRouter>);
    for (const l of ["Dashboard", "Workspaces", "Datasets", "Models", "Dataset experiments", "Subject benchmarks", "Comparisons", "Benchmark evaluation", "Human Review", "Analytics", "Reports", "Settings"])
      expect(screen.getAllByText(l).length).toBeGreaterThan(0);
    for (const l of ["Education tools", "Model Downloads", "Document Library", "Dataset Studio", "Benchmark Studio", "Results & Leaderboards", "Experiment History", "Device Testing"])
      expect(screen.getAllByText(l).length).toBeGreaterThan(0);
  });
});
