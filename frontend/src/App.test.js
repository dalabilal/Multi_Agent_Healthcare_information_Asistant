
import { render, screen } from "@testing-library/react";
import App from "./App";

test("renders the HealthSync dashboard", () => {
  render(<App />);

  expect(
    screen.getByRole("heading", { name: /Health Sync/i })
  ).toBeInTheDocument();

  expect(
    screen.getByRole("heading", { name: /Patient Information/i })
  ).toBeInTheDocument();

  expect(
    screen.getByRole("button", { name: /Submit Information/i })
  ).toBeInTheDocument();
});

test("renders patient input fields", () => {
  render(<App />);

  expect(
    screen.getByLabelText("Patient ID *")
  ).toBeInTheDocument();

  expect(
    screen.getByLabelText("Age")
  ).toBeInTheDocument();

  expect(
    screen.getByLabelText("Current Medications")
  ).toBeInTheDocument();
});
