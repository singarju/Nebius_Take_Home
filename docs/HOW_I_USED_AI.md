# How I used AI

- What AI drafted: the code and tests, the synthetic cases, the case notes, and first drafts of these docs. One agent wrote the wrong-meaning attacks. Another agent labeled every case blind.
- What I decided: the plan and scope, before any code. Every disputed label, and the labels of all 8 live cases. When to keep the verifier strict and when to relax a rule. Which review findings to act on.
- What I checked: I ran the agent live with real keys and read the answers against their sources. An agent drafted each case note from the case's sources ([39b467f]). Two notes needed a correction:
  - `arctic-bad`: my example said S1 records Denmark's deferral. The deferral is in S2, and the note now says S2.
  - `velo-ok`: the answer calls S2's test "independent". S2 says only "our test". The label stays correct, and the note flags the wording.

  I checked each note against its sources and signed off ([c8b468c]). A separate agent reviewed the PR adversarially.
- What live runs caught. Each fix has its own commit:
  - An empty answer passed the verifier. No sentences meant no failures ([cb44e02]).
  - Nemotron's hidden reasoning used 8,343 output tokens and returned nothing ([4ae9458]).
  - The model answered "this year" with 2024 data. The model did not know the date ([4ae9458]).
  - `【S1†L2】` citations. First I named the format in the repair prompt ([41c702c]). The agent eval showed this fix failed. I reversed the decision, and the verifier now reads these citations ([4ee1357]).
- What the adversarial review caught: a gate which a reject-everything verifier passed ([1b461eb]), and uncited text which slipped through sentence splitting ([d9461c2]).

[39b467f]: https://github.com/singarju/Nebius_Take_Home/commit/39b467f
[c8b468c]: https://github.com/singarju/Nebius_Take_Home/commit/c8b468c
[cb44e02]: https://github.com/singarju/Nebius_Take_Home/commit/cb44e02
[4ae9458]: https://github.com/singarju/Nebius_Take_Home/commit/4ae9458
[41c702c]: https://github.com/singarju/Nebius_Take_Home/commit/41c702c
[4ee1357]: https://github.com/singarju/Nebius_Take_Home/commit/4ee1357
[1b461eb]: https://github.com/singarju/Nebius_Take_Home/commit/1b461eb
[d9461c2]: https://github.com/singarju/Nebius_Take_Home/commit/d9461c2

