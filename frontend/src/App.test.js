
import { render, screen } from "@testing-library/react";
import App from "./App";

test("renders the HealthSync dashboard", () => {
  render(<App />);

  expect(
    screen.getByRole("heading", { name: /Health\s*Sync/i })
  ).toBeInTheDocument();

  expect(
    screen.getByRole("heading", { name: /Patient Information/i })
  ).toBeInTheDocument();

  expect(
    screen.getByRole("button", { name: /Run Analysis/i })
  ).toBeInTheDocument();
});

test("renders patient input fields", () => {
  render(<App />);

  expect(
    screen.getByRole("textbox", { name: /Existing Patient ID/i })
  ).toBeInTheDocument();

  expect(
    screen.getByRole("spinbutton", { name: /^Age$/i })
  ).toBeInTheDocument();

  expect(
    screen.getByRole("combobox", { name: /^Sex$/i })
  ).toBeInTheDocument();
});
