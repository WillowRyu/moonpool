# 67. Try the libraries in an example host app

Date: 2027-01-02
Status: Proposed. It adds no rule to SPEC. It is a step on the way to T57 and T58 and does not replace the real host app that T56 asks for.

## Context

T56 selects a real host app, its framework and one useful screen. The maintainer has not named one. Everything after it depends on that: T57 and T58 put the screen into the
app, and T59 and T60 run it on real devices.

So far the libraries ran in apps that were made to test them. Those know the insides, drive their own pages and report what they see. Nobody has used the libraries as an app would that only wants a
screen. Planning such a screen against the public interface has already shown [what is missing](../host-integration-contract.md#what-is-missing).

## Decision

- **An example host app for each platform,** under `examples/`, with one mini app that both share. A small shop shows a shopping list on its home screen, as a card and as a full screen.
- **It is a stranger to the library.** It is a build of its own, outside `native/`, and uses public names only. What it cannot do with them is written down and not worked around.
- **It has no code for tests.** Scripts outside read its screen and touch it as a user does. Faults come from outside too: an ended process, a missing service, a broken package.
- **Plain views and UIKit.** They need no further dependency, and every framework can show a view in the end.
- **Real-app readiness stays pending.** The plan, the results and the pages that quote them say "example" wherever they mean it.

## Consequences

- A real host app later takes over [the contract](../host-integration-contract.md) and its criteria, and runs them again. The rows about the framework, the service and the login will be new.
- The example shows how the calls fit together. It is the first code in this repository that a reader can copy.
- There are two more small apps to keep working. They live outside the sources that the reports of the suites pin, so changing them does not make any suite run again.

## Not chosen

- **Waiting for a real app.** The gaps would show later, when a product waits for them.
- **A screen in the bridge app.** It shares folders, scripts and insides with the tests, so it cannot show that the public interface is enough.
- **React Native, Flutter, Compose or SwiftUI.** Each needs a binding or more dependencies, and a choice between them belongs to the maintainer.
- **A large example.** One screen with every kind of connection is enough to show what fits and what does not.
