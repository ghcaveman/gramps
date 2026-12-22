# GWizard Wikidata Merge

GWizard Wikidata Merge allows users of Gramps to search Wikidata (https://www.wikidata.org) for notable historical figures, pull structured biographical data, family relationships, historical place coordinates, and cross-platform external identifiers (such as WikiTree IDs, FamilySearch IDs, and Find a Grave Memorial IDs), and perform a field-by-field side-by-side comparison and merge with an active Family Tree.

## Key Features

1. **Direct QID & Name Search**: Search by name or lookup directly by Wikidata Q-identifier (e.g. `Q23` for George Washington) or entity URL.
2. **Biographical Statements**:
   - Dates of birth and death with calendar precision.
   - Places of birth, death, and burial with automated resolution of GPS coordinates (latitude/longitude).
   - Wikimedia Commons portrait image linking and automatic downloading.
3. **Relationships**:
   - Parent relationships (Father and Mother).
   - Spouses and marriage dates.
   - Children.
4. **Cross-Platform Genealogical Identifiers**:
   - Extracts and links WikiTree IDs (`P2949`), FamilySearch IDs (`P2889`), Find a Grave IDs (`P535`), VIAF IDs (`P214`), Library of Congress IDs (`P244`), and GND IDs (`P227`).
5. **Multi-Archive Integration**:
   - Integrates with the Multi-Archive Record Scan (`gwizardrecordscan`) as a searchable record source.
   - Integrates with the Multi-Archive Citation Scan (`gwizardcitescan`) to recognize and audit citations of Wikidata entities.
6. **Provenance & Citations**:
   - Automatically maintains a single shared "Wikidata" repository and source.
   - Creates dated per-entity citations.
   - Links the canonical Wikidata entity URL to the merged person.
