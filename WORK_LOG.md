# Work Log

Chronological record of merged PRs and closed issues, maintained automatically
by the Guide role's document maintenance phase. Newest entries first.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)
- [2026-08](work_log/WORK_LOG_2026-08.md)

## Entries

### 2026-12-31

- **Issue #1844** (closed): Resolve GDS layers once in the macro pin checker
- **PR #1857**: Resolve GDS layers once in the macro pin checker

### 2026-12-30

- **PR #1851**: docs: Guide document maintenance update
- **Issue #1811** (closed): Stop rereading the Liberty views for every mismatch population
- **PR #1840**: Reuse each sampling point’s clock pair across mismatch populations
- **Issue #1827** (closed): Reuse the observer sample index for Monte Carlo readback
- **PR #1836**: Reuse the observer float index for Monte Carlo readback
- **Issue #1791** (closed): Stop SNM bisection at floating-point convergence
- **PR #1810**: perf(sim): stop SNM bisection at floating-point convergence
- **Issue #1803** (closed): Reuse the binding corner in the signoff aggregate and write-margin footnote
- **PR #1813**: Reuse the binding corner in the signoff aggregate and write-margin footnote
- **PR #1822**: docs: Guide document maintenance update
- **Issue #1772** (closed): Remove the redundant _b wrapper from the bitcell generator
- **PR #1790**: Use kdb.DBox directly in the bitcell generator
- **Issue #1793** (closed): Keep PDK discovery scratch variables local to the sourced resolver
- **PR #1818**: Keep PDK discovery scratch variables local to the sourced resolver
- **Issue #1706** (closed): Use one net order for macro top-channel pin lookup and routing
- **PR #1734**: Use one net order for macro top-channel pin lookup and routing
- **Issue #1788** (closed): Share Metal1–Metal3 GDS numbers between LEF validation and antenna extraction
- **PR #1806**: views: share the Metal1–Metal3 GDS numbers between LEF validation and antenna extraction
- **Issue #1711** (closed): Hash the delivered-margin SPICE includes once per invocation
- **PR #1733**: Hash the delivered-margin SPICE includes once per invocation
- **Issue #1802** (closed): Read each evidence input pin once during signoff regeneration
- **PR #1808**: Read each evidence input pin once during signoff regeneration
- **Issue #1798** (closed): Reuse scratch_file for raw baseline fixtures in evidence format tests
- **PR #1807**: Reuse scratch_file for raw baseline fixtures
- **Issue #1794** (closed): Inline request_specs in the sense-amp load sweep
- **PR #1809**: refactor: read load-sweep corners directly from request metadata
- **Issue #1762** (closed): Build the fill-area repair command from parsed arguments
- **PR #1787**: Build the fill-area repair command from parsed arguments
- **Issue #1769** (closed): Clip each macro supply slice edge once
- **PR #1789**: Clip each macro supply slice edge once
- **Issue #1767** (closed): Use one access-device terminal decision for bit-line pairing and diffusion
- **PR #1785**: Use one access-device terminal decision for bit-line pairing and diffusion
- **Issue #1715** (closed): Share numeric RESULT parsing between the Monte Carlo and far-cell reducers
- **PR #1732**: Share numeric RESULT parsing between the Monte Carlo and far-cell reducers
- **Issue #1714** (closed): Read the route report once when writing its run record
- **PR #1749**: Read the route report once when writing its run record
- **Issue #1770** (closed): Give each shared OpenSTA report one Tcl command declaration
- **PR #1786**: Give each shared OpenSTA report one Tcl command declaration
- **Issue #1764** (closed): Compute bit-line seam probe offsets once
- **PR #1784**: Compute bit-line seam probe offsets once
- **Issue #1752** (closed): Make collect and parse_pulse require loaded text
- **PR #1773**: Require loaded pulse text in the Liberty generator
- **Issue #1756** (closed): Store the s_en sample with its graded bit-read
- **PR #1778**: Store the s_en sample with its graded bit-read
- **Issue #1761** (closed): Define the write and read charge probes once for both benches
- **PR #1774**: refactor: share charge cycle definitions across both energy benches
- **Issue #1765** (closed): Use deck names to select macro timing source rows
- **PR #1776**: Use deck names to select macro timing source rows
- **Issue #1708** (closed): Use the array symbol ports for the macro schematic’s Xarray bindings
- **PR #1740**: Derive Xarray bindings from the array cell ports
- **Issue #1768** (closed): Reuse CLK edge times across each minimum-pulse deck and request
- **PR #1783**: Reuse CLK edge times across each minimum-pulse deck and request
- **Issue #1718** (closed): Stream Monte Carlo minima in the characterization report
- **PR #1735**: Stream Monte Carlo minima in the characterization report
- **Issue #1766** (closed): Derive measured pin-capacitance edges from their grading windows
- **PR #1777**: Derive pin-cap stimulus edges from grading windows
- **Issue #1771** (closed): Resolve the Monte Carlo record root once for all four artifact paths
- **PR #1781**: refactor: resolve the Monte Carlo record root once
- **PR #1682**: feat: add a delivered-drive far-cell mismatch campaign
- **Issue #1697** (closed): Choose the row DUT once per wordline RC topology
- **PR #1731**: Choose the extracted row once per wordline RC topology
- **Issue #1759** (closed): Fold clock-pulse minima from the validated verdict map
- **PR #1775**: refactor(sim): fold pulse minima from validated verdict maps
- **Issue #1709** (closed): Remove unreachable fallbacks from SNM crossing selection
- **PR #1737**: Remove unreachable fallbacks from SNM crossing selection
- **Issue #1721** (closed): Use the verified arm deck digest when archiving sense-amp sweep logs
- **PR #1744**: Use the verified arm deck digest when archiving sense-amp sweep logs
- **Issue #1725** (closed): Collect receipt header positions while resolving file tables
- **PR #1745**: Collect receipt header positions while resolving file tables
- **Issue #1739** (closed): Use one scratch-file stem per macro LVS compare
- **PR #1760**: Use one scratch-file stem per macro LVS compare
- **Issue #1722** (closed): Share the transient request envelope with the wordline-RC gate
- **PR #1746**: Share the transient request builder with the wordline-RC gate
- **Issue #1723** (closed): Measure macro antenna areas once during LEF verification
- **PR #1757**: views: measure macro antenna areas once during LEF verification
- **Issue #1743** (closed): Replace periphery router obstacle sets with one net or a blocked marker
- **PR #1758**: Store one nearby net or a conflict marker per routing obstacle
- **Issue #1726** (closed): Remove the second UTF-8 decode of the Liberty pulse sweep
- **PR #1748**: Remove the second UTF-8 decode of the Liberty pulse sweep
- **Issue #1712** (closed): Use one negative-control fit status when rendering threshold records
- **PR #1747**: refactor: reuse the negative-control fit status in threshold records
- **Issue #1707** (closed): Share sampled Q operation selection between requests and grading
- **PR #1753**: Share sampled Q operations between requests and grading
- **Issue #1716** (closed): Reuse the coverage filename for each OpenSTA session and verdict
- **PR #1750**: Reuse the coverage filename for each OpenSTA session and verdict
- **Issue #1720** (closed): Compute the three deck request hashes in one place across four builders
- **PR #1751**: Compute the three deck request hashes in one place across four builders
- **Issue #1713** (closed): Derive each smoke read’s mbl and mblb pair from the stored bit in one place
- **PR #1738**: Share the latch-side mapping for macro smoke reads
- **Issue #1717** (closed): Use one axis grid to generate and grade the minimum clock pulse sweep
- **PR #1742**: Use one axis grid to generate and grade the minimum clock pulse sweep
- **Issue #1724** (closed): Register each drawn layer once per SRAM macro build
- **PR #1741**: Register each drawn layer once per SRAM macro build
- **Issue #1699** (closed): Read the operating widths once in the far-cell staging test
- **PR #1727**: Read the expected operating widths once in the far-cell staging test
- **Issue #1710** (closed): Classify tracked raw-output baseline paths once
- **PR #1736**: Classify each raw-output baseline path once
- **Issue #1719** (closed): Use one macro supply-pin mapping in the socket, LEF, and route tools
- **PR #1730**: Use one macro supply-pin mapping in the socket, LEF, and route tools
- **Issue #1693** (closed): Share GDS paths between the layout generator stubs and precheck expectations
- **PR #1729**: Share GDS paths in the layout regeneration fixture
- **Issue #1704** (closed): Reuse iter_cell_texts for the array socket’s two label layers
- **PR #1728**: Reuse iter_cell_texts for the array socket's two label layers
- **Issue #1698** (closed): Use one DUT selection when rendering wordline-RC decks
- **PR #1683**: Use the shared macro DUT in clock-pattern decks
- **Issue #1645** (closed): Use one write-pulse schedule for the SPICE deck and request windows
- **PR #1660**: Use one write-pulse schedule for the SPICE deck and request windows
- **Issue #1648** (closed): Derive both Liberty Q deck families from the measured loads
- **PR #1679**: Derive Liberty delay and slew decks from measured Q loads
- **Issue #1668** (closed): Inline the two private _load calls in mint_mc
- **PR #1700**: Inline the two private _load calls in mint_mc
- **Issue #1661** (closed): Reuse the threshold reducer’s decisions in the sense-amp load sweep
- **PR #1680**: Reuse the threshold reducer’s decisions in the sense-amp load sweep
- **Issue #1688** (closed): Use one item index for both sides of the signoff freshness diff
- **PR #1703**: Use one item index for both sides of the signoff freshness diff
- **Issue #1686** (closed): Reuse one write-case list in the delivered margin grader
- **PR #1705**: Reuse the ordered write cases when grading a corner
- **Issue #1687** (closed): Share the deterministic SNM sweep lookup between grading and record minting
- **PR #1701**: Share deterministic SNM sweep lookup between grading and record minting
- **Issue #1653** (closed): Grade the routed wrapper from the same fields the checker prints
- **PR #1684**: Grade the routed wrapper from the values in its report summary
- **Issue #1690** (closed): Share the BL/BLB stub plan across column slice generation and seam checks
- **PR #1695**: Share the BL/BLB stub plan across column slice generation and seam checks
- **PR #1692**: docs: Guide document maintenance update
- **Issue #1672** (closed): Reuse the duplicate-corner diagnostic in macro timing records
- **PR #1702**: Reuse the duplicate-corner diagnostic in macro timing records
- **Issue #1667** (closed): Share one stage banner parser across the two dispatch suites
- **PR #1678**: Share stage banner parsing across dispatch tests
- **Issue #1689** (closed): Reuse the corner totals in the minted simulation envelope
- **PR #1696**: Reuse corner counts in the simulation evidence envelope
- **Issue #1666** (closed): Use the sense-latch nominal tuple directly for grading and retire nominal_key()
- **PR #1673**: Use the sense-latch nominal tuple directly and retire nominal_key()
- **Issue #1651** (closed): Reuse each far-cell floor delta across the record summary and table
- **PR #1677**: Reuse each far-cell floor delta across the record summary and table
- **Issue #1675** (closed): Return the pinned testbench path set directly from pinned_attestation_paths
- **PR #1694**: refactor: return pinned testbench paths as a set
- **Issue #1659** (closed): Reuse the checked schematic port order in macro LVS requests
- **PR #1669**: Reuse the checked schematic port order in macro LVS requests
- **Issue #1633** (closed): Share clock variant report parsing and bit-line load attribution
- **PR #1663**: Share clock variant report parsing and bit-line load attribution
- **Issue #1646** (closed): Share command setup for the threshold fitter’s two report formats
- **PR #1670**: Share fitter command setup across the threshold report formats
- **Issue #1650** (closed): Quote setup and hold cells under the validated Liberty record headings
- **PR #1658**: Quote Liberty bracket failures under the validated column headings
- **Issue #1647** (closed): Derive pin-cap request and SPICE filenames from one variant stem
- **PR #1657**: Derive pin-cap request and deck names from one variant stem
- **Issue #1629** (closed): Use one artifact manifest directory in the writer and CI checker
- **PR #1655**: Use one artifact manifest directory in the writer and CI checker
- **Issue #1061** (closed): Remove the unreachable unknown-deck fallback from macro timing followups
- **PR #1649**: Drop unreachable unknown-deck fallback from macro timing followups
- **Issue #1616** (closed): Draw both bitcell storage-node straps with one loop
- **PR #1628**: Draw both bitcell storage-node straps with one loop
- **PR #1393**: sim/spec: correct the delivered far-cell write-margin fixture (#1006)
- **Issue #1618** (closed): Reuse the validated PVT key order when grading pin capacitance
- **PR #1631**: Reuse the validated PVT key order in pin-cap grading
- **Issue #1614** (closed): Reuse GDS layer handles within each array build
- **PR #1630**: perf: reuse top-cell shapes per layer in SRAM array builds
- **Issue #1621** (closed): Remove the ineffective spacing check in sense-latch DUT generation
- **PR #1640**: Remove the redundant spacing check from inverted DUT generation
- **Issue #1622** (closed): Key cached Liberty row verdicts by section name and corner
- **PR #1635**: Key cached Liberty row verdicts by section name and corner
- **Issue #1623** (closed): Share direct GDS text traversal in macro layout tools
- **PR #1639**: refactor: share direct GDS text traversal across macro tools
- **Issue #1626** (closed): Group half-VDD crossings once in the smoke read-path rollup
- **PR #1636**: Group half-VDD crossings by stored bit in the smoke read-path rollup
- **Issue #1578** (closed): Score macro top-channel risers directly from their source-block map
- **PR #1599**: Score macro top-channel risers directly from their source-block map
- **Issue #1620** (closed): Parse each simulation ID once in the Liberty corner table reader
- **PR #1638**: Parse each simulation ID once in the Liberty corner table reader
- **Issue #1625** (closed): Share the signoff manifest path with the evidence precheck
- **PR #1634**: Use the grader manifest path for signoff evidence checks
- **Issue #1619** (closed): Reuse Monte Carlo record lines in the characterization report
- **PR #1632**: Reuse Monte Carlo record lines in the characterization report
- **Issue #1613** (closed): Drop the flattened verdict list from macro timing sweep checks
- **PR #1627**: Drop the flattened verdict list from macro timing sweep checks
- **Issue #1586** (closed): Share the column and control layout routing retry loop
- **PR #1602**: Share the column and control layout routing retry loop
- **Issue #1575** (closed): Remove the unused LEF path from views/antenna.py
- **PR #1592**: Remove the unused LEF path from views/antenna.py
- **Issue #1584** (closed): Compute strip implant extents without rescanning gate columns
- **PR #1606**: Derive strip implant extents from the widest devices
- **Issue #1585** (closed): Share the deck loader’s source read and token check
- **PR #1600**: Share the deck loader's source read and token check
- **Issue #1607** (closed): Use corner_matrix.corner_ids for sense-amp replay validation
- **PR #1615**: refactor: use corner_ids for sense-amp replay validation
- **Issue #1605** (closed): Use the Liberty coverage report for cell area and circuit provenance
- **PR #1612**: Render Liberty area and circuit provenance from the coverage report
- **Issue #1603** (closed): Share the rise and fall range formatter in the macro timing checker
- **PR #1617**: Share rise and fall range formatting in the macro timing checker
- **Issue #1598** (closed): Build the macro once for both rail lookup tests
- **PR #1611**: test: share one macro build across rail supply checks
- **Issue #1587** (closed): Index threshold yield report rows once per mint
- **PR #1597**: Index threshold yield report rows once per mint
- **Issue #1579** (closed): Reuse farcell nanosecond conversion and formatting in format_ns
- **PR #1588**: Reuse farcell nanosecond conversion and formatting in format_ns
- **Issue #1604** (closed): Remove duplicate coordinate sorting from the macro box writer
- **PR #1610**: Remove duplicate coordinate sorting from the macro box writer
- **Issue #1571** (closed): Return only the vertical bounds of macro supply straps
- **PR #1593**: Return only the vertical bounds of macro supply straps
- **Issue #1581** (closed): Drop unused transistor polarity from periphery device maps
- **PR #1608**: Drop unused transistor polarity from periphery device maps
- **Issue #1577** (closed): Avoid temporary sets in periphery obstacle checks
- **PR #1601**: Avoid temporary sets in periphery router obstacle checks
- **Issue #1583** (closed): Stop the column bit-line seam check at the first crossing polygon
- **PR #1595**: Stop the column bit-line seam check at the first crossing polygon
- **Issue #1576** (closed): Share Q-word grading between macro timing trials and OPS reports
- **PR #1596**: Share Q-word grading between macro timing trials and OPS reports
- **Issue #1582** (closed): Import the macro pin checker directly in LVS preparation and its unit tests
- **PR #1591**: Import the macro pin checker directly in LVS preparation and its unit tests
- **Issue #1569** (closed): Restore the Liberty freshness fixtures from their original bytes
- **PR #1590**: Restore Liberty freshness fixtures from their original bytes
- **Issue #1580** (closed): Count parsed corners once in bounded deck selection
- **PR #1589**: Count parsed corners once in bounded deck selection
- **Issue #1568** (closed): Use direct region subtraction for macro pin coverage
- **PR #1594**: refactor: use direct region subtraction for macro pin coverage
- **Issue #1560** (closed): Classify bit-line coupling partners in one pass
- **PR #1574**: refactor: classify bit-line coupling partners in one pass
- **Issue #1562** (closed): Share sense-enable trigger clauses between sample and timestamp cards
- **PR #1573**: Share sense-enable crossings between sample and timestamp cards
- **Issue #1555** (closed): Keep the matching column index in Liberty reason checks
- **PR #1566**: Keep the matching column index in Liberty reason checks
- **Issue #1526** (closed): Reuse the first-row index for simulation deck coverage
- **PR #1572**: Reuse the first-row index for simulation deck coverage
- **Issue #1563** (closed): Declare the macro bottom-channel nets by source block
- **PR #1570**: Declare the macro bottom-channel nets by source block
- **Issue #1556** (closed): Reuse capacitance record rows across Liberty input checks
- **PR #1567**: views: project pin-capacitance rows once per Liberty check
- **Issue #1557** (closed): Drop the folded-row buffer in minimum clock pulse grading
- **PR #1565**: Drop the folded-row buffer in minimum clock pulse grading
- **Issue #1561** (closed): Share the via-landing rule in signal and supply route checks
- **PR #1564**: refactor(route): share the via-landing rule in signal and supply checks
- **Issue #1516** (closed): Make latch read-path analysis optional in bl_load.py
- **PR #1545**: Make latch read-path analysis optional in bl_load.py
- **Issue #1531** (closed): Use each periphery row’s widest transistor for strip clearance
- **PR #1551**: Use each periphery row's widest transistor for strip clearance
- **Issue #1549** (closed): Derive Liberty header timing prose from the shipped tables
- **PR #1554**: Derive Liberty header timing prose from shipped tables
- **Issue #1511** (closed): Use one millivolt key for pulse-sweep and CLK-pair rows
- **PR #1538**: Use one millivolt corner key for pulse-sweep and CLK-pair rows
- **Issue #1524** (closed): Remove the duplicate deck citation allowlist from the Liberty checker
- **PR #1543**: Remove the duplicate deck citation allowlist from the Liberty checker
- **Issue #1542** (closed): Reuse the rendered column slice cells when writing GDS
- **PR #1558**: Reuse rendered column slices for GDS output
- **Issue #1528** (closed): Inline the single-use fill_area JSON renderer
- **PR #1540**: refactor: serialize the fill-area report in main
- **Issue #1520** (closed): Read each signoff pin wrapper once
- **PR #1552**: Read each signoff pin wrapper once
- **Issue #1519** (closed): Derive the CLK-cut LVS request from the intact request
- **PR #1539**: Derive the CLK-cut LVS request from the intact request
- **Issue #1527** (closed): Use selected paths directly when citing Liberty records
- **PR #1550**: Reuse selected Liberty record paths for citations and shared parsing
- **Issue #1518** (closed): Remove the unreachable missing-pin assertion in the periphery schematic generator
- **PR #1548**: Remove unreachable missing-pin assertion in periphery schematic generator
- **Issue #1533** (closed): Centralize Monte Carlo seed suffix construction
- **PR #1553**: Centralize Monte Carlo seed suffix construction
- **Issue #1529** (closed): Use shallow copies for top-level report comparison fixtures
- **PR #1536**: test: use shallow copies for report comparison fixtures
- **Issue #1532** (closed): Initialize far-cell reduction state once before dispatching by variant
- **PR #1547**: Initialize far-cell reducer state before variant dispatch
- **Issue #1523** (closed): Isolate the SNM parser test's scratch file
- **PR #1541**: test: give the SNM parser test its own temporary directory
- **Issue #1530** (closed): Share address timing checks between the OpenSTA read and write scenes
- **PR #1546**: Share address timing checks between the OpenSTA read and write scenes
- **Issue #1525** (closed): Derive BL and BLB bindings once for paired SRAM slices
- **PR #1544**: Derive BL and BLB bindings once for paired SRAM slices
- **Issue #1508** (closed): Remove the unused IMP_SPACE alias from the periphery engine
- **PR #1535**: Remove unused IMP_SPACE alias from the periphery engine
- **Issue #1517** (closed): Build Liberty timing tables in the shipped-entry loop
- **PR #1534**: Build Liberty timing tables when a corner ships
- **Issue #1513** (closed): Reuse bus maxima when rendering pin-capacitance bit spread
- **PR #1537**: Reuse device-load maxima for pin-capacitance spread
- **Issue #1492** (closed): Reuse validated corner names in Liberty coverage
- **PR #1512**: Reuse validated corner names in Liberty coverage
- **Issue #1457** (closed): Remove scratch JSON writes from sense-amp replay
- **PR #1476**: Remove scratch JSON writes from sense-amp replay
- **Issue #1462** (closed): Compute the expected corner set once when checking far-cell operating widths
- **PR #1474**: Compute the expected corner set once when checking far-cell operating widths
- **Issue #1485** (closed): Skip Q-bit SPICE card construction when grading sense-latch polarity reports
- **PR #1505**: sim: skip Q-bit card construction when grading sense-latch polarity reports
- **Issue #1489** (closed): Accumulate the route extent without storing clipped points
- **PR #1501**: Accumulate the route extent without storing clipped points
- **Issue #1499** (closed): Stream array schematic rows without buffering the entire sheet
- **PR #1506**: perf: stream array schematic lines as they are generated
- **Issue #1479** (closed): Remove the unused FIRST_EDGE import from macro timing after #1418
- **PR #1510**: Remove the unused FIRST_EDGE import from macro timing
- **Issue #1498** (closed): Read the ERC supply spec once in the connectivity ledger test
- **PR #1507**: test: read the ERC supply spec once in the connectivity ledger test
- **Issue #1496** (closed): Set corners once when assembling klt sim requests
- **PR #1509**: refactor: set simulation corners when building requests
- **Issue #1500** (closed): Derive bit-line complements and column selects in one device pass
- **PR #1521**: Derive bit-line complements and column selects in one device pass
- **Issue #1502** (closed): Reuse macro timing grading diagnostics in the Sources table
- **PR #1514**: Reuse macro timing grading diagnostics in the Sources table
- **Issue #1472** (closed): Share the macro SPICE bias cards with the pin-capacitance generator
- **PR #1515**: Share the macro SPICE bias cards with the pin-capacitance generator
- **PR #1504**: Stop scanning signal pin routes after a wire landing
- **PR #1503**: Collect provenance finding keys directly and drop the unused value map
- **PR #1497**: Keep antenna pin probes with their routing-layer region
- **PR #1493**: Derive clock-pattern width probes from active operations
- **PR #1491**: refactor: use one OpenSTA Tcl formatter for setup and hold constraints
- **PR #1475**: refactor: share the in-cycle crossing formatter in macro smoke probes
- **PR #1482**: refactor: use census mode for bit-line net discovery
- **PR #1477**: refactor: reuse the periphery router's immutable terminal sets
- **PR #1490**: refactor: bind signoff voltage and time formatters to str.format
- **PR #1473**: refactor: drop unused units from far-cell result keys
- **PR #1488**: Read each macro timing report’s netlist identity once
- **PR #1468**: refactor: validate each Liberty capacitance header once
- **PR #1487**: refactor: make the CLK crossing threshold explicit
- **PR #1467**: refactor: use direct terminal lookups for bit-line diffusion geometry
- **PR #1471**: refactor: fold macro timing sweeps in one traversal
- **PR #1469**: Reuse the stored write-margin record ID for the delta
- **PR #1470**: refactor: compare macro report fields using dictionary key views
- **Issue #1494** (closed): Stop scanning signal pin routes once a wire reaches the pin
- **Issue #1495** (closed): Collect provenance finding keys directly and drop the unused value map
- **Issue #1458** (closed): Keep antenna pin probes with their routing-layer region
- **Issue #1481** (closed): Remove SPICE card construction from clock-pattern grading
- **Issue #1483** (closed): Use one OpenSTA Tcl formatter for setup and hold constraints
- **Issue #1459** (closed): Share the in-cycle crossing formatter in macro smoke probes
- **Issue #1463** (closed): Use census mode for bit-line net discovery
- **Issue #1461** (closed): Reuse the periphery router’s immutable terminal sets
- **Issue #1484** (closed): Simplify signoff voltage and time formatters with bound str.format methods
- **Issue #1452** (closed): Drop unused unit labels from far-cell result key lists
- **Issue #1480** (closed): Read each macro timing report’s netlist identity once
- **Issue #1448** (closed): Validate each Liberty capacitance header once
- **Issue #1478** (closed): Use vdd_fraction directly for CLK and retire the single-use half_vdd wrapper
- **Issue #1439** (closed): Use direct terminal lookups for bit-line diffusion geometry
- **Issue #1455** (closed): Fold macro timing sweeps without rewalking the sorted offsets
- **Issue #1454** (closed): Reuse the stored write-margin record ID for the delta
- **Issue #1453** (closed): Use dictionary key views for the macro report field union
- **PR #1466**: refactor: index source labels during macro layout import
- **PR #1464**: refactor: grade clock-pattern wordline widths in one pass
- **PR #1465**: refactor: build the evidence checker's tracked path set in tracked_files()
- **PR #1460**: docs: Guide document maintenance update
- **PR #1456**: refactor: remove the route checker's sha256 forwarding wrapper
- **PR #1450**: Reuse each clk-pattern variant's validated cycle data across body and request
- **PR #1436**: Return SNM result text directly to the deck adapter
- **PR #1444**: Read the shared DUT once per write-pulse grading invocation
- **PR #1451**: refactor: collect corner comparison summaries while rendering rows
- **PR #1449**: Reuse the shared OPS decoder for macro timing stimuli
- **PR #1445**: Reuse verified corner include bytes in sense-amp evidence collection
- **PR #1443**: Derive the routed signal-pin total from the access counts
- **PR #1415**: Skip metal antenna measurements in the LEF flow
- **PR #1428**: Keep the bit-line load consistent across each clock sweep
- **PR #1441**: Use one filename stem for threshold samples and fit reports
- **PR #1440**: Reuse staged corner IDs in deterministic and far-cell request metadata
- **PR #1421**: Collect OpenSTA diagnostics while reading report blocks
- **PR #1426**: Reuse the smoke bench clock schedule in macro timing
- **PR #1433**: Reuse the selected corner IDs when writing macro timing follow-ups
- **PR #1414**: Apply each LEF antenna negative control to one pin
- **PR #1420**: refactor(layout): build macro LVS pin declarations from bitcell labels
- **PR #1423**: Drop the unused bulk net from periphery MOS tuples
- **PR #1419**: Derive signoff aggregates from per-corner verdicts
- **PR #1422**: Index periphery gates by column during strip placement
- **PR #1427**: Remove the unused sample-instant latch differential map
- **PR #1417**: Count Liberty attribute names once per group
- **PR #1416**: Pass the resolved model path directly to the Monte Carlo corner renderer
- **PR #1407**: Transform macro layer bounds directly in the clearance check
- **PR #1410**: test(route): check the five input paths without re-hashing them
- **PR #1412**: Reuse staged evidence digests from duplicate scan through upload verification
- **PR #1411**: refactor: use the bit-line classifier directly in request generation
- **PR #1413**: Share the synthetic SNM sweep fixture between extractor and adapter tests
- **PR #1408**: fill_area: reuse grown keep-outs by source layer and spacing
- **PR #1409**: refactor: extend the baseline smoke request for bit-line loads
- **Issue #1442** (closed): Index source labels during macro layout import
- **Issue #1447** (closed): Grade clock-pattern wordline widths in one pass without a temporary list
- **Issue #1446** (closed): Build the evidence checker’s tracked path set directly in tracked_files()
- **Issue #1437** (closed): Remove the route checker’s sha256 forwarding wrapper
- **Issue #1438** (closed): Reuse validated cycle data across each clk-pattern SPICE body and probe list
- **Issue #1403** (closed): Return SNM result text directly to the deck adapter
- **Issue #1431** (closed): Read the shared write-pulse DUT once per grading invocation
- **Issue #1435** (closed): Collect corner comparison summaries while rendering their rows
- **Issue #1425** (closed): Decode macro timing cycle bits with the shared op_bits helper
- **Issue #1434** (closed): Reuse validated corner include bytes in sense-amp evidence collection
- **Issue #1432** (closed): Derive the routed signal-pin total from the access counts
- **Issue #1371** (closed): Skip JSON-only metal measurements in the LEF flow
- **Issue #1397** (closed): Keep the extracted load consistent across each clock sweep
- **Issue #1429** (closed): Use one filename stem for threshold samples and fit reports
- **Issue #1424** (closed): Reuse staged corner IDs in deterministic and far-cell request metadata
- **Issue #1390** (closed): Collect OpenSTA diagnostics while reading report blocks
- **Issue #1418** (closed): Use the smoke bench clock schedule directly in macro timing
- **Issue #1392** (closed): Reuse the selected corner IDs when writing macro timing follow-ups
- **Issue #1394** (closed): Apply each LEF antenna negative control to one pin
- **Issue #1406** (closed): Build macro LVS pin declarations directly from bitcell labels
- **Issue #1401** (closed): Stop retaining unused MOS bulk nets in the periphery parser
- **Issue #1370** (closed): Derive the signoff aggregate from its rendered corner verdicts
- **Issue #1384** (closed): Build the periphery gate column index directly during placement
- **Issue #1402** (closed): Remove the unused sample-instant latch differential copy from read-path grading
- **Issue #1399** (closed): Count Liberty attribute names once per group
- **Issue #1396** (closed): Pass the resolved model path directly to the Monte Carlo corner renderer
- **Issue #1383** (closed): Transform the macro bounds directly in the clearance check
- **Issue #1400** (closed): Check the five route input paths without hashing their files twice
- **Issue #1404** (closed): Reuse staged evidence digests from duplicate scan through upload verification
- **Issue #1386** (closed): Use the shared bit-line classifier directly in request generation and retire bitline_nets
- **Issue #1395** (closed): Share the synthetic SNM sweep fixture between extractor and deck adapter tests
- **Issue #1382** (closed): Reuse grown fill keep-outs by source layer and spacing
- **Issue #1389** (closed): Reuse the baseline smoke request for both bit-line load variants
- **PR #1385**: Remove the redundant staging flag from simulation unit writers
- **PR #1391**: Reuse the graded simulator streams in sense-amp load sweep collection
- **PR #1373**: perf(sim): reuse sampled loop residuals for the SNM deficit
- **PR #1358**: Group threshold Monte Carlo draws by corner during reduction
- **PR #1348**: fix: skip the layout load for the 20 fF smoke control
- **PR #1381**: pin-cap: read each window endpoint once
- **PR #1379**: Drop redundant uniqueness check on shipped and omitted PVT IDs
- **PR #1380**: Merge each macro supply source layer once
- **PR #1374**: Reuse the manifest file digest helper for route records
- **PR #1349**: Read characterization timestamps directly from selected records
- **PR #1378**: Share the far-cell pulse include between staging and reduction
- **PR #1372**: Reuse cached pin geometry when emitting periphery symbols
- **PR #1375**: Parse receipt file references during the section walk
- **PR #1377**: Build the missing-bit mask while decoding each Q word
- **PR #1189**: docs(sim): diagnose nine CLK pair failures from stored Q samples
- **PR #1376**: Use the recorded time and Git SHA for Monte Carlo IDs
- **PR #1367**: Count coverage blocks during validation
- **PR #1360**: Count minimum-clock-pulse variants once per axis
- **PR #1345**: refactor(sim): drop always-true with_90 filter from wordline RC request builder
- **PR #1362**: layout: draw row-decoder trunks with the shared add_strap helper
- **PR #1356**: Group Liberty timing tables and capacitance by pin
- **PR #1354**: Collect Monte Carlo determinism values during raw-log classification
- **PR #1355**: Use the scored coordinates to draw macro top-channel risers
- **PR #1365**: Use the ratified macro pin order in the shared bench renderer
- **PR #1351**: perf: classify each device once during bit-line load derivation
- **PR #1366**: Index only the macro instance's terminals in the route checker
- **PR #1361**: Build Liberty Q delay and slew tables with one shared loop
- **PR #1352**: Pass record text directly to the Liberty table parser
- **PR #1363**: Keep Monte Carlo samples and seed labels in one batch
- **PR #1347**: Remove four redundant sorts from the macro timing renderer
- **PR #1350**: Select clock-pattern request corners directly from the recorded pairs
- **PR #1346**: Compute the COMP fill region once per measurement
- **PR #1310**: Count pin label names once in the macro pin checker
- **PR #1318**: Validate Liberty pulse rows at lookup and read each traced axis once
- **PR #1339**: Return the periphery device map directly from the shared netlist engine
- **PR #1333**: Select the far-cell write-trip minimum and corner together
- **PR #1281**: Inline the wl0 lookup and fix bottom pins at row 2
- **PR #1317**: Emit corner evidence from validated grading rows
- **PR #1325**: Remove the receipt warning's backward heading scan
- **PR #1296**: Remove unused fixture inputs from the far-cell reducer tests
- **PR #1279**: Decode write-pulse Q and width samples once per passing corner
- **PR #1323**: Find the stable CLK minimum after the last failing grid point
- **PR #1314**: Format only the three DRC violations shown by the route checker
- **Issue #1320** (closed): Remove the redundant staging flag from simulation unit writers
- **Issue #1330** (closed): Reuse the graded simulator streams in sense-amp load sweep collection
- **Issue #1357** (closed): Reuse the sampled SNM loop residuals for the signed deficit
- **Issue #1327** (closed): Group threshold Monte Carlo draws by corner before emitting levels
- **Issue #1322** (closed): Generate the 20 fF macro-smoke control without reading the layout load
- **Issue #1334** (closed): Read each pin-capacitance window endpoint once
- **Issue #1326** (closed): Drop the redundant uniqueness check on shipped and omitted PVT IDs
- **Issue #1329** (closed): Merge each macro supply source layer once
- **Issue #1369** (closed): Reuse the manifest file digest helper for route records
- **Issue #1331** (closed): Read characterization provenance timestamps without building a field map
- **Issue #1353** (closed): Share the far-cell pulse include between staging and reduction
- **Issue #1368** (closed): Reuse cached pin geometry when emitting periphery symbols
- **Issue #1342** (closed): Parse receipt file references in the section walker
- **Issue #1364** (closed): Derive the Q-word missing-bit count and mask from one probe pass
- **Issue #1097** (closed): Track the nine CLK pair failures at the layout-derived bit-line load
- **Issue #1359** (closed): Use one Git lookup and UTC timestamp for Monte Carlo record IDs and provenance
- **Issue #1341** (closed): Count validated coverage blocks during the existing envelope scan
- **Issue #1336** (closed): Count minimum-clock-pulse variants once per axis
- **Issue #1315** (closed): Remove the always-true with_90 filter from the wordline RC request builder
- **Issue #1321** (closed): Reuse the shared Metal2 geometry for row-decoder trunks
- **Issue #1338** (closed): Group Liberty timing and capacitance by pin before rendering
- **Issue #1344** (closed): Collect Monte Carlo determinism values during raw-log classification
- **Issue #1306** (closed): Use the scored coordinates to draw macro top-channel risers
- **Issue #1319** (closed): Use the ratified pin order in the shared SRAM bench renderer
- **Issue #1340** (closed): Classify each device once when deriving the bit-line load
- **Issue #1337** (closed): Index only the macro instance’s terminals in the route checker
- **Issue #1324** (closed): Build Liberty Q delay and slew tables with one shared loop
- **Issue #1343** (closed): Pass record text directly to the Liberty table parser
- **Issue #1308** (closed): Keep reduced Monte Carlo samples and seed labels in one batch map
- **Issue #1335** (closed): Remove four redundant sorts from the macro timing renderer
- **Issue #1307** (closed): Select clock-pattern request corners directly from the recorded pairs
- **Issue #1332** (closed): Compute the shared COMP fill geometry once per measurement
- **Issue #1298** (closed): Use a frequency count to report duplicate pin names
- **Issue #1258** (closed): Validate each Liberty pulse row at lookup and read its axis once per trace
- **Issue #1290** (closed): Return the periphery device map directly from the shared netlist engine
- **Issue #1302** (closed): Derive the far-cell write-trip minimum and its corner from the same row
- **Issue #1262** (closed): Inline the wl0 label lookup and fix the periphery bottom-pin endpoint at row 2
- **Issue #1292** (closed): Emit corner evidence from the validated grading rows
- **Issue #1293** (closed): Remove the receipt warning’s backward heading scan
- **Issue #1232** (closed): Remove unused fixture inputs from the far-cell reducer tests
- **Issue #1250** (closed): Decode write-pulse Q and width samples once per passing corner
- **Issue #1301** (closed): Find the stable CLK minimum after the last failing grid point
- **Issue #1294** (closed): Format only the three DRC violations shown by the route checker
- **PR #1295**: Derive the common poly pad row from existing strip bounds
- **PR #1311**: refactor(layout): keep routing channel counts on control strip rows
- **PR #1312**: layout: derive supply strap rows from Plan.rails
- **PR #1286**: Sort macro LVS top-cell labels once
- **PR #1246**: sim: write-pulse evidence backs the offered CLK clocks (54/54 corner-clock rows)
- **PR #1316**: Reuse the validated timing summary when Liberty delay and slew share a record
- **PR #1313**: test: compare committed 20 fF control request with its generator
- **PR #1260**: Share read-path summaries between check-klt and path-table
- **PR #1300**: Use access_power.op_index directly in the sense-latch polarity experiment
- **PR #1271**: refactor: simplify layout report path prefixes
- **PR #1277**: Reuse the periphery router's search tree when emitting route nodes
- **PR #1287**: Group macro timing Sources rows in one corner pass per deck
- **PR #1309**: Use fnmatch.filter directly in the evidence document selector
- **PR #1274**: refactor(views): format antenna statements once per signal pin
- **PR #1291**: Use the shared mismatch-off manifest when reducing sense-amp load sweeps
- **PR #1270**: route check: build the via-coordinate set once per signal path
- **PR #1280**: Render the macro bench clock directly from per-pulse timing
- **PR #1242**: Use one report-writing path for host-klt curated DRC
- **PR #1283**: Use the shared macro pin order for pin-capacitance decks
- **PR #1231**: Share missing-deck explanations in the Liberty generator
- **PR #1289**: Share WL0 segment parsing between the wordline generators
- **PR #1282**: Share OpenSTA Q path reports between delay and slew checks
- **PR #1288**: Select the first OpenSTA report line by check kind
- **PR #1203**: Share SNM sweep grading between the CLI and deck adapter
- **PR #1276**: Reuse the shared Metal2 strap helper in column slices
- **PR #1275**: Share the repo-copy lookup between artifact storage and manifest CI
- **PR #1269**: Drop unused rail-row bookkeeping from the row-path generator
- **PR #1284**: Return range directly from _middle_rows in the column layout generator
- **PR #1272**: Remove unused Monte Carlo summary fields
- **PR #1252**: Read the minimum-width table once per clock-pattern generation run
- **PR #1234**: Share Monte Carlo command diagnostics and exit status
- **PR #1218**: Use the declared GF180 include paths in deck-mode requests
- **PR #1255**: refactor(views): require the collected maps in Liberty coverage_report
- **PR #1210**: Share explicit corner serialization across simulation requests
- **PR #1248**: Return the top rail row from periphery strip placement
- **PR #1244**: Read the T1 klt pin once in layout/reports/generate.sh
- **PR #1238**: Read the CLK pair record once during Liberty validation
- **PR #1226**: Reuse want_count for the intact macro LVS net check
- **PR #1240**: Reuse probed routing regions when measuring macro antenna areas
- **PR #1237**: Remove duplicate file reads from artifact hash tests
- **PR #1236**: views: use one pinned klt release for the Liberty report and controls
- **PR #1235**: Read both CLK pulse widths from one OpenSTA report
- **PR #1233**: Use one Monte Carlo record provenance path and retire minted_by()
- **PR #1196**: test: check write-margin mint and store paths together
- **Issue #1278** (closed): Derive the common poly pad row from existing strip bounds
- **Issue #1305** (closed): Put each control-block strip's routing channel count on its strip row
- **Issue #1285** (closed): Remove Plan’s parallel supply-rail indexes
- **Issue #1256** (closed): Sort top-cell labels once when preparing macro LVS inputs
- **Issue #1297** (closed): Reuse the validated timing summary when Liberty delay and slew share a record
- **Issue #1299** (closed): Compare the committed 20 fF control request directly with its generator
- **Issue #1219** (closed): Share read-path summaries between the smoke checker and evidence table
- **Issue #1251** (closed): Use access_power.op_index directly in the sense-latch polarity experiment
- **Issue #1243** (closed): Remove unused replacement values from layout report path scrubbing
- **Issue #1268** (closed): Reuse the periphery router's search tree when emitting route nodes
- **Issue #1265** (closed): Group macro timing Sources rows in one corner pass per deck
- **Issue #1303** (closed): Use fnmatch.filter directly in the evidence document selector
- **Issue #1254** (closed): Drop the redundant antenna output check in add_to_lef
- **Issue #1273** (closed): Use the shared mismatch-off manifest when reducing sense-amp load sweeps
- **Issue #1247** (closed): Build the route checker’s via-coordinate set once per signal path
- **Issue #1241** (closed): Emit the per-cycle V1CLK card directly from the macro bench renderer
- **Issue #1220** (closed): Use one report-writing path for host-klt curated DRC
- **Issue #1261** (closed): Derive pincap.py XDUT port order from check_macro_pins.expected()
- **Issue #1212** (closed): Share missing-deck explanations across Liberty timing and slew records
- **Issue #1266** (closed): Share WL0 segment scaling and endpoint discovery between the wordline generators
- **Issue #1267** (closed): Share OpenSTA Q path reports between delay and slew checks
- **Issue #1264** (closed): Select the first OpenSTA report line directly by check kind
- **Issue #1169** (closed): Share the SNM prepare-and-score path across the CLI and deck adapter
- **Issue #1245** (closed): Draw column supply straps with the shared Metal2 helper
- **Issue #1263** (closed): Share the repo-copy lookup between artifact storage and manifest CI
- **Issue #1249** (closed): Drop unused rail-row bookkeeping from the row-path generator
- **Issue #1259** (closed): Return range directly from _middle_rows in the column layout generator
- **Issue #1253** (closed): Drop unread fields from the characterization report's Monte Carlo summary
- **Issue #1223** (closed): Load one minimum-width table per clock-pattern generation run
- **Issue #1221** (closed): Share Monte Carlo command diagnostics and exit status
- **Issue #1194** (closed): Use the declared GF180 include paths in deck-mode requests
- **Issue #1228** (closed): Require the two collected maps in Liberty coverage_report and drop empty fallbacks
- **Issue #1204** (closed): Share explicit corner serialization across simulation requests
- **Issue #1211** (closed): Return only the top rail row from periphery strip placement
- **Issue #1227** (closed): Read the T1 klt pin once in layout/reports/generate.sh
- **Issue #1209** (closed): Read the selected CLK pair record once during Liberty validation
- **Issue #1207** (closed): Reuse want_count for the intact macro LVS net check
- **Issue #1208** (closed): Reuse the probed routing regions when measuring macro antenna areas
- **Issue #1222** (closed): Drop repeated artifact hash reads through identical test aliases
- **Issue #1225** (closed): Use one pinned klt release for the Liberty report and its controls
- **Issue #1229** (closed): Read both CLK pulse widths from one OpenSTA report
- **Issue #1213** (closed): Use one Monte Carlo record provenance path and retire minted_by()
- **Issue #1186** (closed): Check write-margin mint and store paths together in the runner test
- **PR #1230**: Pass the single routed DRC report directly to the provenance checker
- **PR #1216**: Use one GDS input for macro LEF and antenna verification
- **PR #1217**: Return whole-word trial status directly in macro timing
- **PR #1215**: docs: Guide document maintenance update
- **PR #1201**: liberty: reuse parsed pulse rows when the layout-load sweep is selected
- **PR #1214**: Inline the signoff renderer's default_repo_root wrapper
- **PR #1200**: Inline bit voltage selection in ideal_word
- **PR #1180**: Simplify macro timing corner selection
- **PR #1202**: Decode clock-pattern Q and wordline probes together
- **PR #1206**: Use the shared Liberty corner formatter in the write-pulse bench
- **PR #1205**: Remove test-only corner axis exports from deck_adapter and check actual corner selection
- **PR #1199**: Use one spacing value per fill script in the fill-area estimate
- **PR #1198**: Reuse graded read-path rows for the smoke checker's OPEN count
- **PR #1197**: Share the four fit columns in sense-amp threshold records
- **PR #1192**: Archive the same sense-amp report that collection validates
- **PR #1183**: Remove grade_set_captured from FixtureGradingTest
- **PR #1177**: Index write-pulse rows during corner validation
- **PR #1176**: test(ci): share runner setup and launch across the three stubbed suites
- **PR #1175**: Share the passing socket-check assertions across both scratch paths
- **PR #1174**: Share rise and fall handling in the Liberty generator's delay and transition rows
- **PR #1173**: Reuse the characterization record parser for the far-cell ideal control
- **PR #1172**: Remove unused signoff grader version-file constant
- **PR #1171**: Build write-pulse variants from the grader's existing clock map
- **PR #1170**: test(liberty): check the checker's shared corner_table binding
- **PR #1167**: Reuse the shared PWL emitter for pin-capacitance stimulus
- **PR #1163**: Index layout-load smoke measurements once per corner
- **PR #1158**: docs: Guide document maintenance update
- **PR #1152**: Build clock-deck load banners and cards from one file read
- **PR #1151**: test: use one ordered sweep list per SNM CLI and adapter parity case
- **PR #1150**: sim: reuse the signoff metric lookup in corner-record comparisons
- **PR #1149**: perf: reuse the parsed bit-line extraction for the slim report
- **PR #1147**: Scan shared signoff records once per evidence load
- **PR #1146**: Reuse the route checker's streaming digest in the run-record writer
- **PR #1145**: Reuse the manifest checker's SHA-256 reader for raw evidence pins
- **PR #1144**: perf(sim): read the clock-pair record once per fold
- **PR #1137**: Parse each shipped Liberty view once during validation
- **PR #1133**: Derive the idle clock-pattern schedule from its cycle table
- **PR #1132**: docs: Guide document maintenance update
- **PR #1131**: Use one CLK sweep snapshot for widths and load attribution
- **PR #1130**: Call the manifest checker directly in CheckTests
- **PR #1125**: sim: write-pulse bench for the stated CLK bounds (#1006 criterion 3 still OPEN)
- **Issue #1224** (closed): Pass the single routed DRC report directly to the provenance checker
- **Issue #1195** (closed): Use one GDS input for macro LEF and antenna verification
- **Issue #1193** (closed): Return the whole-word trial status directly in macro timing
- **Issue #1182** (closed): Reuse parsed pulse rows when Liberty selects the layout-load sweep
- **Issue #1185** (closed): Inline the signoff renderer’s default_repo_root wrapper while preserving relocation checks
- **Issue #1188** (closed): Inline the single-use bit voltage helper in ideal_word
- **Issue #1162** (closed): Use one replacement rule for macro timing corner rows in merged()
- **Issue #1184** (closed): Decode clock-pattern Q and wordline probes together
- **Issue #1181** (closed): Use the shared Liberty corner formatter to locate write-pulse views
- **Issue #1190** (closed): Share the four fit columns in sense-amp threshold records
- **Issue #1187** (closed): Reuse graded read-path rows for the smoke checker’s OPEN count
- **Issue #1178** (closed): Use one spacing value per fill script in the fill-area estimate
- **Issue #1168** (closed): Remove the test-only corner axis exports from deck_adapter and check actual corner selection
- **Issue #1165** (closed): Check the Liberty checker’s shared corner_table binding and drop its unused formatter import
- **Issue #1164** (closed): Index write-pulse rows during corner validation
- **Issue #1161** (closed): Share rise and fall handling in the Liberty generator’s delay and transition rows
- **Issue #1160** (closed): Remove the unused KLT_VERSION_FILE constant from the signoff grader
- **Issue #1159** (closed): Archive the same sense-amp report that collection validates
- **Issue #1157** (closed): Share the passing socket-check assertions across both scratch paths
- **Issue #1156** (closed): Reuse the shared PWL emitter for pin-capacitance stimulus
- **Issue #1155** (closed): Remove grade_set_captured from FixtureGradingTest
- **Issue #1154** (closed): Build write-pulse variants from the grader's existing clock map
- **Issue #1153** (closed): Reuse the characterization record parser for the far-cell ideal control
- **Issue #1148** (closed): Share shell runner setup and launch across the three stubbed CI suites
- **Issue #1143** (closed): Index layout-load smoke measurements once per corner
- **Issue #1142** (closed): Scan shared access-time records once per signoff evidence load
- **Issue #1141** (closed): Reuse the signoff metric lookup in corner-record comparisons
- **Issue #1140** (closed): Use one ordered sweep list per SNM CLI and adapter parity case
- **Issue #1139** (closed): Derive both bit-line PEX outputs from one raw report read
- **Issue #1138** (closed): Build clock-deck load banners and cards from one file read
- **Issue #1136** (closed): Remove per-corner Markdown reparsing from fold-pairs
- **Issue #1135** (closed): Reuse the route verifier's streaming digest in the run-record writer
- **Issue #1134** (closed): Reuse the manifest checker’s streaming SHA-256 reader for raw evidence pins
- **Issue #1129** (closed): Call the manifest checker directly in CheckTests
- **Issue #1128** (closed): Use one CLK sweep snapshot for widths and load attribution
- **Issue #1127** (closed): Parse each delivered Liberty view once for timing and capacitance checks
- **Issue #1126** (closed): Derive the idle clock-pattern schedule from its cycle table
### 2026-12-29

- **PR #1124**: docs: Guide document maintenance update
- **PR #1123**: docs: Guide document maintenance update
- **PR #1117**: docs: Guide document maintenance update
- **PR #1108**: docs: Guide document maintenance update
- **PR #1122**: chore(loom): resync installed Loom to v0.20.203
- **PR #1121**: refactor(sim): share deck_adapter's SHA-256 helper (#1120)
- **PR #1119**: spec: state the demonstrated clock period of the 256x32 macro (#1027)
- **PR #1118**: refactor(sim): decode each clock-pattern report once per command
- **PR #1115**: views: state CLK pulse-width pairs recorded passing together (#1104)
- **Issue #1120** (closed): Share deck_adapter's SHA-256 helper in the threshold and far-cell campaigns
- **Issue #1027** (closed): spec: state a clock period for the 256x32 macro (market finding F1 on #1009)
- **Issue #1116** (closed): Decode each clock-pattern report only once per command
- **Issue #1104** (closed): Liberty min_pulse_width tables state two CLK minima that fail when applied together

- **PR #1114**: refactor(sim): build the threshold-record mint test's repeated mint() call in one helper
- **PR #1111**: views: state the bit-line load of the Liberty CLK pulse-width tables (#1095)
- **PR #1112**: refactor(sim): share one per-report RESULT printer between the two clock graders
- **PR #1053**: sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (#1010)
- **PR #1109**: chore(loom): resync installed Loom to v0.20.200
- **Issue #1113** (closed): Build the threshold-record mint test's repeated mint() call in one helper
- **Issue #1095** (closed): State the measurement load of the Liberty CLK pulse-width tables
- **Issue #1110** (closed): Share one per-report RESULT printer between the two clock graders
- **Issue #1010** (closed): sim: sweep the CLK pulse width at the layout-derived bit-line load and collect sim/clk-pattern (follow-up to #1006)

### 2026-12-28

- **PR #1107**: chore(loom): resync installed Loom to v0.20.199
- **PR #1106**: refactor(sim/pin-cap): build the empty-array control with reduced_array()
- **Issue #1105** (closed): Build the pin-cap empty-array control with reduced_array() instead of a hand-written copy
- **PR #1101**: chore(loom): resync installed Loom to v0.20.196
- **PR #1039**: feat: measured input pin capacitance in the Liberty views (#1014)
- **Issue #1014** (closed): Measure input pin capacitance and write it into the 27 Liberty views
- **Issue #1096** (closed): Document why the CLK pulse-width header change refreshes routed evidence

### 2026-12-27

- **PR #1093**: refactor: remove the unread REQUIRED_DECKS constant from views/gen_liberty.py
- **PR #1089**: chore(loom): resync installed Loom to v0.20.192
- **Issue #1092** (closed): Remove the unread REQUIRED_DECKS constant from views/gen_liberty.py

### 2026-12-26

- **PR #1087**: refactor(sim): time macro timing edges through one Q crossing-window filter
- **PR #1085**: refactor(sim): reuse the selected nominal corner row in the threshold record minter
- **PR #1083**: test(sim): reuse the modeled-flop helpers in the two macro timing trial tests
- **PR #1081**: refactor: render Liberty corner metadata from the coverage entry
- **PR #1080**: test(views): write the CheckLef LEF and GDS fixture in one helper
- **PR #1079**: chore(loom): resync installed Loom to v0.20.187
- **PR #1075**: refactor(sim): share the PWL stimulus loop through klt_bench.pwl
- **PR #1076**: refactor(layout): remove the --skip-lint bypass from commit_report.py (#1026)
- **PR #1074**: sim: retire the gen-variant generator for the finished #869 read-path diagnosis (#1029)
- **Issue #1086** (closed): Use one Q crossing-window filter for delay and slew
- **Issue #1084** (closed): Reuse the selected nominal corner row in the threshold record minter
- **Issue #1082** (closed): Reuse the modeled-flop helpers in the two macro timing trial tests
- **Issue #1078** (closed): Render Liberty corner metadata from the shipped coverage entry
- **Issue #1077** (closed): Share LEF and GDS fixture writes between the two CheckLef test helpers
- **Issue #1042** (closed): Build the sim benches' PWL source strings with one shared helper
- **Issue #1026** (closed): Remove the --skip-lint bypass from commit_report.py, which only its tests use
- **Issue #1029** (closed): Retire the gen-variant generator for the finished #869 read-path diagnosis, keeping its committed files
- **PR #1072**: refactor(views): reuse the flattened Poly2 region in the antenna measurement
- **PR #1069**: refactor(sim): share one check() and test runner across the sim/lib test scripts
- **Issue #1070** (closed): Reuse the flattened Poly2 region in the macro antenna measurement
- **Issue #1067** (closed): Share one check() and test runner across the six sim/lib test scripts that copy them
- **PR #1068**: refactor(sim): read the access-power grader's corner matrix once
- **PR #1065**: feat(views): carry the macro pins' antenna areas in the LEF, measured on the GDS (#1059)
- **PR #1063**: refactor(sim): derive the clock-pattern grader's expected wl_en names once per report
- **PR #1064**: refactor: drop four optional parameters that no caller passes
- **PR #1060**: test(sim): discover tests by name in test_mint_corner_records.py (#1057)
- **PR #1056**: refactor(sim): define the timing record's table headings once for its renderer and the Liberty generator
- **PR #1054**: refactor: share the klt stub fixture across runner tests
- **PR #1051**: chore(loom): resync installed Loom to v0.20.186
- **PR #1050**: refactor(sim): read each clock-pulse sweep report once in grade-set
- **PR #1047**: refactor: share one streaming SHA-256 reader between the artifact store and the manifest checker
- **Issue #1066** (closed): Reuse one matrix_keys() result for access-power grading and the corner total
- **Issue #1059** (closed): sram_256x32.lef carries no ANTENNA statements, so a router cannot check or repair antenna on nets that reach the macro
- **Issue #1055** (closed): Reuse the clock-pattern probe names across report corners
- **Issue #1062** (closed): Drop four optional parameters that no caller passes (init_words, route_all, pin_of, Cell)
- **Issue #1057** (closed): Run the skipped corner_logs_to test by discovering tests in test_mint_corner_records.py
- **Issue #1052** (closed): Define the timing-record table headers once for the renderer and the Liberty generator
- **Issue #1044** (closed): Share the stub-tool scaffolding among the three runner control-flow suites
- **Issue #1049** (closed): Read each clock-pulse sweep report once
- **Issue #1045** (closed): Reuse the artifact store’s streaming SHA-256 loop in the manifest checker
- **PR #1046**: refactor(sim): share the repeated corner-ID guard between the clock graders
- **Issue #1043** (closed): Share the duplicate corner-ID guard between the two clock graders

### 2026-12-25

- **PR #1041**: refactor: inline the defaulted parameters no caller overrides in the layout generators and sim/CI helpers
- **PR #1040**: test: delete six unread leftovers from test files
- **PR #1038**: refactor: drop the uncalled --repo option and the unused widths() tag parameter
- **PR #1031**: sim: include the one macro DUT netlist from the timing and pulse-width decks
- **PR #1025**: refactor: drop the unused --key and --limit-min overrides from mc-reduce
- **PR #1034**: chore(loom): resync installed Loom to v0.20.184
- **Issue #1018** (closed): Inline the defaulted parameters that no caller overrides in the layout generators and sim/CI helpers
- **Issue #1037** (closed): Delete six unread leftovers from test files (imports, locals, a helper, a parameter)
- **Issue #1036** (closed): Remove the uncalled --repo option and an unused widths() parameter
- **Issue #958** (closed): Include the one checked-in macro DUT netlist from the timing and pulse-width decks and drop the two copies
- **Issue #991** (closed): Drop the unused --key and --limit-min overrides from mc-reduce
- **PR #1033**: sim: layout-derived bit-line load option for the CLK pulse-width sweep (part of #1010)
- **PR #1030**: layout: fix column/row generator imports so verify.sh runs again (#1020)
- **PR #1024**: refactor: replace write-margin compare_records.py with the shared corner-record comparator
- **Issue #1020** (closed): layout/verify.sh fails at step 1 on main: the column and row generators import L_METAL3_LBL from periphery/engine.py, which #1001 stopped re-exporting
- **Issue #995** (closed): Replace the write-margin-only PEX delta script with the shared corner-record comparator
- **PR #1022**: refactor: remove the Liberty checker's test-only validate_out_dir and check_fresh
- **PR #1009**: spec: state the CLK pulse widths shown so far and the input setup/hold bound (#1006)
- **PR #1023**: layout: drop the unread full-array extraction (step 7) from the self-check
- **PR #1019**: refactor: drop the unpassed --exp-dir and --instance options and an unused local in array_cell
- **Issue #992** (closed): Remove the Liberty checker's two test-only entry points (validate_out_dir, check_fresh)
- **Issue #986** (closed): Drop the unread full-array extraction (step 7) from the layout self-check
- **Issue #1017** (closed): Drop the unpassed --exp-dir and --instance options and an unused local in array_cell
- **Issue #1003** (closed): Remove the mc_plan wrapper that only tests have called since the single planning pass

### 2026-12-24

- **PR #1012**: docs(sim): correct the threshold_campaign.py usage docstring
- **PR #1008**: refactor(views): drop uncalled --target, --rows and --cols from gen_socket.py
- **Issue #1011** (closed): Fix the threshold_campaign.py docstring: it documents a mint subcommand that does not exist
- **Issue #1007** (closed): Drop the uncalled --target, --rows and --cols options from gen_socket.py
- **PR #1004**: feat(evidence): pin grandfathered raw bytes by hash; store the klt pex access-time run
- **PR #1002**: feat(evidence): refuse new raw run output in CI; store the klt sim benches and corner logs
- **PR #1001**: refactor: remove parameters, constants and imports nothing reads
- **PR #999**: feat(artifacts): wire the artifact store into the write-margin runner; first stored run, verified live
- **PR #264**: feat: store new evidence bytes in the artifact store, commit manifests only
- **Issue #262** (closed): Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **Issue #1000** (closed): Remove parameters, constants and imports that nothing reads
- **PR #996**: chore(loom): resync installed Loom to v0.20.176
- **PR #949**: docs: record chip-level density closure with a fill-area estimate
- **PR #962**: feat: re-collect macro timing and clock pulse on the committed netlist and regenerate the Liberty views
- **Issue #861** (closed): Record chip-level density closure and the integrator obligations for the macro (8 native-deck density violations)
- **Issue #939** (closed): Re-collect macro timing and minimum clock pulse on the committed netlist and regenerate the Liberty views
- **Issue #285** (closed): T1 item 4 (LVS): re-run array LVS under pinned klt 0.8.0 so its input binds a committed file (input_verified is null)

### 2026-12-23

- **Issue #974** (closed): Write-margin negative control: 40% of its draws are excluded on the grounded bench
- **PR #990**: perf: classify tracked binaries in one git pass in the hygiene gate
- **Issue #988** (closed): Read tracked binaries in one git pass in the repo-hygiene gate
- **PR #987**: refactor: share one record-identity lookup across evidence minters
- **Issue #985** (closed): Use the shared record-identity helpers in the threshold record minter and drop its private copies
- **PR #984**: refactor: share periphery device-row implant and well drawing
- **Issue #983** (closed): Draw periphery device-row implants and wells from one engine function
- **PR #982**: fix: share one run-directory rule across the deck-report reducers
- **Issue #981** (closed): Use one run-directory rule in all three deck-report reducers

### 2026-12-22

- **PR #978**: refactor: render the macro bench deck body from one function
- **Issue #837** (closed): Render the macro bench deck body from one function in the smoke, pulse-width and timing generators
- **PR #977**: refactor(reports): share the supply ERC steps between array and macro
- **PR #975**: test: parse the timing and pulse records once in CheckerTest.setUp
- **PR #973**: fix: validate yield reports before minting Monte Carlo records
- **Issue #972** (closed): Share the supply ERC report steps between the array and macro
- **Issue #971** (closed): Drop the duplicate timing and pulse record reads in CheckerTest.setUp
- **Issue #969** (closed): Monte Carlo record minter writes a record and exits 0 when klt yield fails
- **PR #970**: fix(sim): re-collect write-margin Monte Carlo on the grounded bench
- **PR #967**: refactor: select the Liberty checker's four records once per run
- **PR #965**: fix(measurements): scope the gf180mcuC correction to historical records
- **Issue #963** (closed): Write-margin Monte Carlo yield and Cpk are still from the floating-VSS fixture
- **Issue #964** (closed): Select the Liberty checker’s four record paths once per fresh run
- **Issue #961** (closed): Correct the PDK variant attribution in the characterization report introduction
- **PR #960**: fix(sim): tie the bitcell VSS to ground and re-collect the records
- **PR #957**: docs(reports): re-quote macro DRC coverage, index macro supply ERC
- **PR #959**: fix(sim): grade far-cell units with threshold_campaign's unit checks
- **Issue #950** (closed): Bitcell testbenches never tie the cell's VSS to ground: write-margin and access-time cells float about 0.2 V at hot corners
- **Issue #954** (closed): layout/reports/README.md misquotes the macro DRC coverage and omits erc-macro-supply.json, both now cited by the T1 verdict
- **Issue #956** (closed): Reuse threshold_campaign's unit checks in the far-cell reducer instead of its three copies
- **PR #952**: feat: re-base the T1 verdict of record on the assembled macro
- **PR #953**: chore(loom): resync installed Loom to v0.20.165
- **PR #951**: test(sim): record the far-cell write margin on the centre-fed wordline
- **Issue #946** (closed): Re-base the T1 verdict of record on the assembled macro (items 2, 3, 4 and 11)
- **Issue #848** (closed): Measure far-cell write margin on the centre-fed wordline
- **PR #947**: docs: record the ruling that re-bases the T1 verdict on the macro
- **PR #827**: Bump Repo Skills 0.29.20 -> 0.29.29
- **PR #945**: chore(loom): resync installed Loom to v0.20.164
- **PR #942**: fix: cite Liberty records by the paths the generator read
- **Issue #858** (closed): Decide whether the T1 verdict of record grades the assembled macro or the array core
- **Issue #940** (closed): Use one source selection rule for Liberty characterization records
- **PR #938**: fix: gate the sense latch pull-ups from wl_en
- **PR #943**: refactor: share crossing level validation across timing graders
- **PR #930**: refactor(sim): share macro timing edge verdicts in one finalizer
- **PR #937**: refactor: share Liberty deck collection count validation
- **PR #935**: docs: clarify sample availability and verdict precedence in SRAM graders
- **PR #934**: fix: read macro timing arc trials through the shared scalar reader
- **Issue #869** (closed): Macro read returns 1 for a stored 0 at the layout-derived bit-line load, at all 27 corners
- **Issue #941** (closed): Share resolved crossing voltage validation across macro timing graders
- **Issue #926** (closed): Share the verdict rule for macro delay and slew graders
- **Issue #936** (closed): Share the Liberty generator’s collection count check
- **Issue #927** (closed): Grading-contract tables understate the shared reader's sample-availability rule
- **Issue #906** (closed): Use the shared scalar measurement reader for macro timing arc trials
- **PR #932**: refactor: share rail classification across macro graders
- **PR #928**: perf: read a shared Liberty delay and slew record once per run
- **PR #929**: refactor(sim): share the access-charge cards via charge_probes()
- **PR #921**: feat(sim): record the sense-latch load comparison at nine corners
- **PR #924**: fix(sim): reject invalid scalar probes in power and polarity grading
- **Issue #931** (closed): Use one strict rail classifier for macro word, gate and timing grading
- **Issue #922** (closed): Read a shared delay and slew record once during Liberty generation
- **Issue #923** (closed): Share the access-charge measurement cards between access-power and sense-latch polarity
- **Issue #876** (closed): Sense latch carries a systematic input offset of about 0.3 V under the io_slice loading
- **Issue #919** (closed): Share scalar sample decoding in the access-power and sense-latch polarity graders
- **PR #920**: refactor: hash the route run record from the checker's artifact list
- **PR #914**: test(sim): record the latch-to-flop read path at both bit-line loads
- **PR #917**: refactor: read selected Liberty deck tables through one reader
- **Issue #918** (closed): Share the route run record's required artifact list with its writer
- **Issue #913** (closed): Use one selected deck table reader in the Liberty generator
- **PR #912**: feat: link the measured Liberty view into the route run of record
- **PR #910**: perf: parse a shared Liberty source record once per validation
- **PR #911**: refactor(sim): share macro timing deck grades with the checker
- **PR #907**: perf: reuse graded digests in the route verifier's record check
- **PR #865**: feat(views): characterize Q output slew for the Liberty timing views
- **PR #905**: refactor: read the Liberty cell area through the shared LEF parser
- **PR #899**: feat(sim): measure sense-latch offset across four load conditions
- **PR #900**: refactor(sim): grade the layout-load bench from shared Q-word rows
- **Issue #896** (closed): Link a measured Liberty view into the place-and-route wrapper run
- **Issue #908** (closed): Parse a shared delay and slew record once in Liberty validation
- **Issue #909** (closed): Use the macro timing deck grade in both checker and record output
- **Issue #903** (closed): Reuse the route verifier's digests for artifacts it already reads
- **Issue #838** (closed): Characterize Q output slew for the shipped Liberty timing views
- **Issue #901** (closed): Use the shared LEF parser for Liberty cell area
- **Issue #895** (closed): Use shared Q-word rows for the layout-load grader and directional counts

### 2026-12-21

- **PR #902**: fix: interpolate the goodness-of-fit cutoff in threshold records
- **PR #898**: test: build clock-pulse grader fixtures from a scenario table
- **PR #891**: fix: keep the SRAM macro's wells 3.6 um inside its side edges
- **PR #897**: fix: explain --outdir when a threshold report redacts its run directory
- **Issue #893** (closed): Threshold record minter prints {GOF_FLAG:g} literally
- **Issue #870** (closed): Build the clock-pulse grader's stub reports in the test from one scenario table
- **Issue #867** (closed): The macro's N-well reaches its left and right outline edges: a stock flow's row end caps land on it (112 DRC violations in the routed wrapper)
- **Issue #886** (closed): Explain how to locate the run directory when a threshold report redacts outdir
- **PR #872**: feat(sim): macro smoke at the layout-extracted bit-line load; read fails at 27/27 corners
- **PR #892**: refactor(sim): roll up macro smoke verdicts from rebuilt Q-word rows
- **PR #877**: feat(sim): add sense-amp offset Monte Carlo bench and record
- **PR #889**: refactor(views): mint LEF abstracts with klt 0.10.1, drop FOREIGN rewrite
- **PR #888**: refactor(views): use one reason-to-row matcher in the Liberty checker
- **PR #864**: feat(views): check Liberty timing views against the macro LEF with klt
- **PR #874**: feat(sim): paired bench for sense-latch precharge polarity
- **PR #883**: fix(views): end the Liberty checker's record table at any heading
- **PR #880**: docs: record sram_256x32 as the decided macro cell name
- **Issue #851** (closed): Measure macro read and write at a layout-derived bit-line load
- **Issue #890** (closed): Roll up the macro smoke verdict from its already reconstructed Q-word rows
- **Issue #856** (closed): Measure sense-amp input offset under device mismatch
- **Issue #887** (closed): Drop views/set_lef_foreign.py by generating LEF with a klt release that writes FOREIGN correctly
- **Issue #885** (closed): Reuse the Liberty checker's record-cell reason matcher for omitted corners
- **Issue #857** (closed): Read the Liberty views with klt liberty check
- **Issue #854** (closed): Measure how sense-latch precharge polarity affects SRAM reads and writes
- **Issue #882** (closed): Close the independent Liberty record reader’s table at section boundaries
- **Issue #847** (closed): Record a spec decision for the macro cell name (sram_256x32 vs consumer's gf180_sram_256x32)
- **PR #879**: refactor(views): share the LEF syntax reader between both LEF checks
- **PR #860**: feat(macro-timing): add arc_d_zero deck and write its D brackets into the Liberty views
- **PR #878**: test(ci): share the exec-capable stub directory between Python suites
- **PR #859**: fix(sim): stop fractional temperatures filling ratified corner rows
- **PR #852**: fix(sim): regrade macro smoke record to seven sampled words
- **PR #846**: chore(layout): run the macro LVS on released klt 0.10.1
- **Issue #875** (closed): Share the LEF syntax reader between the geometry and routed-net checks
- **Issue #840** (closed): Measure falling-data setup and rising-data hold for SRAM writes
- **Issue #881** (closed): views: name the line a refused LEF statement opened on
- **Issue #863** (closed): Share one exec-capable fixture directory helper across the Python tool-stub suites
- **Issue #841** (closed): Keep fractional temperatures out of ratified corner results
- **Issue #843** (closed): Correct the macro smoke record’s sampled-word count
- **Issue #835** (closed): Qualify the full macro LVS on released klt 0.10.1
- **PR #868**: feat(views): place and route one macro instance against the LEF abstract
- **PR #866**: feat(layout): run the PDK's native DRC deck on the assembled macro
- **PR #862**: fix: account for Monte Carlo failures using the request manifest
- **PR #853**: fix(sim): verify corner coverage for full macro smoke sweeps
- **PR #833**: docs: refresh the roadmap to 2026-12-21
- **PR #845**: fix(views): fail a Liberty corner whose OpenROAD session exits nonzero
- **PR #844**: fix(sim): reject repeated corner_id rows in min-clock-pulse reports before grading
- **Issue #855** (closed): Route a one-macro wrapper against the macro LEF abstract
- **Issue #849** (closed): Check the assembled macro GDS with the gf180mcuD native DRC deck
- **Issue #850** (closed): Account Monte Carlo infra failures from the request's unit manifest
- **Issue #842** (closed): Verify corner coverage before reporting a full macro smoke pass
- **Issue #836** (closed): Fail Liberty verification when an OpenROAD process exits unsuccessfully
- **Issue #839** (closed): Reject duplicate corner rows before grading minimum clock pulse widths
- **Issue #831** (closed): Build canonical simulation record claims from the signoff claim fragments
- **PR #832**: refactor(sim): derive corner-record claims from signoff selector
- **Issue #437** (closed): Migrate the pex write-margin by-hand legs off the retired run_corner_sweep.sh (deck-mode port + parity receipt)
- **PR #829**: feat(sim): pex write-margin deck-mode parity receipt, both legs
- **Issue #247** (closed): Assemble the sram_256x32 macro GDS with pins, macro DRC and LVS

### 2026-12-19

- **PR #825**: refactor(sim): mint envelope verdicts via the shared signoff verdict
- **PR #823**: refactor(layout): look up band rail bounds once per slice and supply
- **PR #822**: refactor(sim): gate PEX write-margin mint on reducer exit status
- **Issue #824** (closed): Reuse the signoff margin verdict in the sim envelope
- **Issue #821** (closed): Reuse precharge rail bounds in the macro generator
- **Issue #820** (closed): Use the reducer exit status to gate PEX write-margin minting

### 2026-12-18

- **Issue #813** (closed): Retire the standalone layout report status command
- **PR #818**: refactor(reports): retire the standalone status subcommand
- **Issue #810** (closed): Use the shared corner and root helpers in the PEX write-margin comparator
- **PR #817**: refactor(sim): read PEX delta corner order and root from their owners

### 2026-12-16

- **PR #815**: Bump Repo Skills 0.27.3 -> 0.29.20
- **PR #811**: chore(loom): resync installed Loom to v0.20.144
- **PR #807**: refactor: source Monte Carlo mint paths from deck_adapter.FAMILIES
- **PR #805**: refactor(sim): read MC corner names from corner_matrix directly
- **PR #804**: refactor: drop the Liberty generate() and check_out_dir() forwarders
- **PR #803**: docs: drop the stale macro LVS status from Liberty view headers
- **PR #802**: refactor: move the receipt-text wrappers out of the evidence-format checker
- **Issue #806** (closed): Use the deck adapter's experiment paths when minting Monte Carlo records
- **Issue #769** (closed): Read Monte Carlo corner definitions directly from corner_matrix
- **Issue #790** (closed): Retire the paths-only and diagnostics-only Liberty entry points
- **Issue #770** (closed): Remove the stale macro LVS status from Liberty views
- **Issue #760** (closed): Move test-only receipt parsing wrappers out of the evidence-format checker
- **PR #642**: chore(loom): resync installed Loom to v0.20.136

### 2026-12-15

- **Issue #799** (closed): Read only the SPICE port header for macro pin checks
- **PR #800**: perf(design): read only the SPICE port header for macro pin checks
- **Issue #796** (closed): Drop explicit polygon merges from the macro half-array check
- **PR #798**: perf(layout): drop explicit merges from the macro half-array check
- **Issue #795** (closed): Select text shapes directly in macro layout tools
- **PR #797**: refactor: select macro layout labels with KLayout's text iterator
- **Issue #793** (closed): Limit macro LVS cut checks to the cut window
- **PR #794**: perf(layout): limit the macro LVS cut checks to the cut window
- **Issue #778** (closed): Skip unused engine log reads in paired Monte Carlo SNM reduction
- **PR #782**: perf(sim): skip unused engine log reads in paired MC SNM reduction
- **Issue #788** (closed): Remove the Git dependency from the standalone macro GDS and LEF pin checks
- **PR #792**: fix: run the standalone pin checkers from a source export
- **Issue #789** (closed): Skip whole-layer polygon merges when checking pin coverage
- **PR #791**: perf(layout): skip whole-layer merges in the macro pin check
- **Issue #781** (closed): Share SNM sweep preparation between the CLI and deck adapter
- **PR #786**: refactor(sim): share SNM sweep preparation between CLI and adapter
- **Issue #783** (closed): Share socket pin and outline serialization between the array and macro
- **PR #785**: refactor(views): deduplicate socket outline and pin serialization
- **Issue #775** (closed): Run socket-check regression tests through the views verifier
- **PR #779**: test: run socket-check verdict tests through views/verify.sh itself
- **Issue #780** (closed): Remove the macro LVS shell source assertion
- **PR #784**: test: replace macro LVS source assertion with dispatch coverage
- **PR #776**: fix: read the pulse sweep's Result table through one shared reader
- **Issue #772** (closed): Share the pulse sweep Result reader between timing generators
- **PR #777**: refactor: mint sim envelope via the shared corner evidence loader
- **Issue #774** (closed): Reuse the shared corner evidence loader for the simulation signoff envelope
- **PR #771**: feat(layout): macro LVS over the committed GDS with klt's own anchors
- **Issue #665** (closed): Use native klt anchors for macro LVS
- **PR #764**: test(ci): share the stub fixture directory between dispatch suites
- **PR #768**: refactor: score macro riser gaps from sorted adjacent pairs
- **PR #766**: refactor: take corner provenance timestamps from the selected bytes
- **PR #765**: fix(sim): take MC request corners from the unit planning pass
- **Issue #755** (closed): Deduplicate noexec handling in layout dispatch checks
- **Issue #762** (closed): Score macro riser spacing with adjacent pairs
- **Issue #763** (closed): Reuse selected PVT record bytes for characterization timestamps
- **Issue #758** (closed): Use planned corner IDs in Monte Carlo request metadata
- **Issue #750** (closed): Pinned-file drift is caught only by the slow signoff re-grade; the ci.yml prose warning did not hold (recurrence after #459)
- **PR #759**: feat: add offline signoff pin drift check to the repo-hygiene job
- **Issue #748** (closed): Keep the ERC placeholder fixture in its coverage tests
- **PR #752**: refactor: move ERC placeholder fixture into coverage contract tests
- **Issue #757** (closed): Select text shapes directly when generating socket descriptors
- **PR #761**: refactor: select socket labels with KLayout’s text iterator
- **Issue #744** (closed): Share the compact extraction report policy
- **PR #754**: refactor: share the compact extraction report policy in generate.sh
- **Issue #751** (closed): Share the scratch repository fixture in evidence-format tests
- **PR #756**: test: share the scratch repo fixture in evidence-format tests
- **Issue #725** (closed): Read the socket-check verdict without a status file
- **PR #730**: fix(views): capture the socket-check status once from stdin
- **Issue #726** (closed): Reuse one Tcl script for all Liberty verification corners
- **PR #735**: refactor(views): reuse one Tcl script across OpenSTA sessions
- **Issue #743** (closed): Resolve literal receipt paths directly from the tracked set
- **PR #749**: refactor: resolve literal receipt paths by tracked-set membership
- **Issue #742** (closed): Reject malformed layout self-check arguments before regeneration
- **PR #747**: fix(layout): reject malformed self-check arguments before regeneration
- **Issue #734** (closed): Run macro report comparison tests without parsing verify.sh
- **PR #739**: refactor: move the verify.sh report comparison to a shared script
- **Issue #723** (closed): Reuse one GDS list for layout regeneration and grid precheck
- **PR #733**: fix(layout): check regenerated GDS against HEAD from one list

- **Issue #737** (closed): Import the shared macro pin checker directly in view tools
- **PR #745**: refactor: import the macro pin checker directly in the view tools
- **Issue #736** (closed): Limit Liberty freshness checks to the generated output paths
- **PR #741**: fix: limit Liberty freshness check to generator output paths
- **Issue #714** (closed): Share the decision record’s PVT table reader
- **PR #721**: refactor(views): share the decision record's corner-table reader
- **Issue #729** (closed): Carry selected simulation records through signoff generation
- **PR #738**: refactor: return the selected record's bytes from the claim selector
- **Issue #731** (closed): Bind minimum pulse width to its named result section
- **PR #740**: fix: read pulse citations from the pulse record's Result table
- **Issue #717** (closed): Check CLK-to-Q citations against their edge column
- **PR #722**: fix: verify CLK-to-Q citations against their edge column
- **Issue #724** (closed): Collect macro LEF checker GDS layers once
- **PR #728**: refactor: collect LEF checker labels and drawn metal in one GDS pass
- **Issue #716** (closed): Reuse the delivered Liberty bytes in fresh-mode checks
- **PR #727**: refactor(views): read each delivered Liberty file once per invocation
- **Issue #710** (closed): Use the parsed family mode in Monte Carlo planning and reduction
- **PR #720**: refactor: drop the MC mode string round-trip from the deck adapter
- **Issue #711** (closed): Reject repeated Liberty attributes in one place
- **PR #719**: fix(views): reject repeated Liberty attributes once per group
- **Issue #712** (closed): Derive OpenSTA setup and hold coverage keys from the reported pin and edge
- **PR #718**: refactor(views): declare OpenSTA setup and hold checks once
- **Issue #709** (closed): Use the coverage report paths when writing .lib files
- **PR #715**: refactor: write Liberty files from the coverage report's paths
- **Issue #702** (closed): Reuse parsed receipt sections for inventory validation and warnings
- **PR #707**: refactor: walk receipt sections once in the evidence-format gate
- **Issue #705** (closed): Derive required Liberty decks from their metadata
- **PR #708**: refactor(views): derive required Liberty decks from their metadata maps
- **Issue #701** (closed): Use one comparison for macro LEF report verdicts and diagnostics
- **PR #706**: fix(views): use one comparison for step 5 verdicts and diagnostics
- **Issue #700** (closed): Classify Liberty tokens in the lexer
- **PR #703**: refactor: classify Liberty tokens in the lexer, drop the rematch
- **Issue #692** (closed): Compare Liberty timing axes without flattening them
- **PR #696**: fix: compare Liberty timing axes per axis in the coverage check
- **Issue #697** (closed): Declare OpenSTA scene checks directly
- **PR #699**: refactor(views): declare OpenSTA scene checks as Check directly
- **Issue #691** (closed): Read staged DUT inputs once per deck-mode request
- **PR #698**: fix(sim): snapshot staged DUT inputs once per deck-mode request
- **Issue #690** (closed): Share the Liberty corner naming rule
- **PR #695**: refactor(views): move the Liberty corner naming rule into one module
- **Issue #689** (closed): Read OpenSTA report boundaries once per transcript
- **PR #693**: fix(views): match OpenSTA report END markers in full, in one pass
- **PR #687**: refactor(layout): read each periphery GDS once in the macro generator
- **Issue #684** (closed): Read each periphery GDS once during macro assembly
- **PR #683**: fix: compose corner-record snapshots from the validated source bytes
- **Issue #682** (closed): Reuse validated testbench bytes when minting corner records
- **PR #688**: refactor(views): build check_lef's LEF coverage regions in one pass
- **Issue #685** (closed): Build the LEF coverage regions in one pass
- **Issue #678** (closed): Reuse setup and hold brackets across macro timing record tables
- **PR #679**: refactor(sim): fold timing record brackets once per arc row
- **Issue #680** (closed): Reuse timing-row verdicts in the Liberty verifier
- **PR #681**: refactor: reuse timing-row verdicts across Liberty checker passes
- **Issue #675** (closed): Read each selected corner record once when minting the simulation signoff envelope
- **PR #677**: refactor: read each corner record once when minting the sim envelope

### 2026-12-14

- **PR #674**: refactor: read each Markdown doc once in the evidence-format gate
- **Issue #672** (closed): Read each Markdown document once in the evidence-format gate
- **PR #673**: refactor(views): build Liberty CLI summaries without a read-back
- **Issue #670** (closed): Reuse Liberty coverage counts in CLI summaries
- **PR #671**: refactor: select each corner record once for the report
- **Issue #669** (closed): Reuse deterministic evidence across characterization report sections
- **PR #668**: test: isolate generator argv in characterization report tests
- **Issue #667** (closed): Isolate unittest arguments in characterization report tests
- **PR #659**: perf(sim): index deck unit ids in the shared coverage check
- **Issue #654** (closed): Index deck unit IDs once when checking report coverage
- **PR #666**: refactor: select each Monte Carlo record once for the report
- **Issue #664** (closed): Select Monte Carlo records once for the characterization report
- **PR #663**: refactor(reports): print DRC summaries from their own report write
- **Issue #661** (closed): Print layout DRC summaries when writing their reports
- **PR #653**: refactor(sim): share one binding-corner selector for signoff rollups
- **Issue #647** (closed): Share binding-corner selection for incomplete signoff records
- **PR #662**: refactor(views): parse Liberty subgroup headers once
- **Issue #656** (closed): Parse Liberty subgroup headers once
- **PR #658**: perf(reports): drop omitted extraction fields before rewriting paths
- **Issue #651** (closed): Drop omitted extraction fields before rewriting report paths
- **PR #657**: refactor: drop the unused single-sweep SNM mode from the MC adapter
- **Issue #652** (closed): Remove the unused single-sweep SNM mode from the Monte Carlo adapter
- **PR #655**: refactor(views): return check_lef's PASS line from its single validation pass
- **Issue #649** (closed): Build the LEF check summary from the inputs already validated
- **PR #650**: refactor: reuse the coverage block iterator in the signoff validator
- **Issue #648** (closed): Reuse the coverage block iterator in the signoff validator
- **PR #646**: fix(sim): stop write-margin PEX run at a failed leg step
- **Issue #645** (closed): Stop buffering PEX write-margin legs to recover record IDs
- **PR #644**: refactor: derive MC deck modes from the shared family configuration
- **Issue #643** (closed): Derive Monte Carlo sweep output names from shared testbench configuration

### 2026-12-13

- **PR #639**: chore(ci): discover Python harness tests by directory
- **PR #633**: chore(loom): resync installed Loom to v0.20.125
- **Issue #637** (closed): Discover Python harness test scripts by directory to avoid npm test merge conflicts
- **PR #636**: fix(erc): mint array supply report with valid coverage records
- **Issue #635** (closed): T1 item 11 — reproduce the array ERC record without lossy coverage placeholders

### 2026-12-10

- **PR #624**: refactor(views): key OpenSTA Q load index on the check, not its label
- **Issue #620** (closed): Keep OpenSTA Q load selection independent of diagnostic labels
- **PR #628**: refactor(signoff): share the pinned klt grader between regeneration and CI
- **Issue #623** (closed): Share the pinned klt grader between signoff regeneration and CI
- **PR #630**: fix(views): compare regenerated socket descriptors in scratch
- **Issue #626** (closed): Compare regenerated socket descriptors without rewriting the checkout
- **PR #627**: test: gate generate-dispatch stubs on exec check (noexec /tmp)
- **Issue #621** (closed): Dispatch test can overwrite tracked LVS and DRC reports when /tmp is noexec
- **PR #625**: refactor(layout): drop redundant standalone extracts in self-check 5c-5e
- **Issue #573** (closed): Remove five duplicate extraction runs from the layout self-check
- **PR #622**: refactor(sim): macro timing reuses smoke reduced_array via optional ops
- **PR #619**: refactor: share pre-extracted LVS request construction
- **Issue #579** (closed): Reuse the smoke reduced-array renderer in macro timing
- **Issue #618** (closed): Share construction of pre-extracted bitcell and array LVS requests

### 2026-12-08

- **PR #614**: chore(loom): resync installed Loom to v0.20.112
- **PR #613**: docs: drop closed-issue rows from ROADMAP "Blocked and waiting"
- **PR #612**: refactor: share one klt report corner label formatter in klt_bench
- **PR #593**: docs(sim): state write-margin bench's stiff-VDD BLB bias
- **Issue #611** (closed): Share the klt report corner label formatter instead of two hand-built copies
- **Issue #609** (closed): ROADMAP.md "Blocked and waiting" still lists four closed issues as waiting (#230, #272, #252, #197)
- **Issue #588** (closed): write-margin bench: stiff VDD complement bit line makes L_trip optimistic; state or re-bench
- **PR #608**: docs: refresh ROADMAP entries that still name landed or closed work
- **PR #607**: refactor: build Liberty corner lookups once per record table in gen_liberty
- **Issue #606** (closed): ROADMAP.md Now list and Blocked table still name landed work (items 2-4, closed #201/#206)
- **PR #605**: docs: refresh README and ROADMAP deliverable status for the shipped macro views
- **PR #604**: refactor(sim): merge macro timing reports into one deck group per deck name
- **Issue #603** (closed): Build Liberty record corner lookups once per table
- **PR #602**: refactor: build Liberty corner tables once per corner in gen_liberty
- **PR #601**: test: generate the Liberty checker fixture once per class
- **Issue #600** (closed): Write-margin pass rule is strictly positive, but the margin's net bias near zero is unbounded
- **Issue #599** (closed): Generate the Liberty checker test fixture once per class
- **Issue #598** (closed): Build Liberty timing tables once per corner
- **PR #597**: test(ci): dedupe scripts/ci file-path loaders onto load_module
- **Issue #595** (closed): Dedupe _load in test_macro_lvs.py onto layout.common.load_module
- **Issue #594** (closed): Keep only selected corner rows when merging macro timing reports
- **PR #592**: refactor(sim): validate pulse sweep variants once per axis in grade-set
- **Issue #591** (closed): Root README.md and ROADMAP.md understate which spec/sram.md deliverables are on main
- **Issue #590** (closed): Validate pulse sweep variants once per axis
- **Issue #197** (closed): Macro-interface LEF and Liberty views, and unratified pin details, needed by an SoC consumer

### 2026-12-07

- **PR #589**: feat: generate Liberty timing views of the 1RW SRAM macro
- **Issue #200** (closed): Generate Liberty timing views for the 1RW macro across ratified corners
- **PR #586**: fix(sim): take the clock-pulse table's corners from the ratified matrix
- **PR #581**: feat(sim): complete the macro pin timing corner coverage and add the 100 fF load point
- **Issue #585** (closed): Use the ratified corner matrix for clock-pulse evidence
- **Issue #559** (closed): Measure macro pin timing for the 1RW SRAM Liberty tables
- **PR #583**: fix(sim): join timing reports to the corner matrix through the shared index
- **PR #580**: test(sim): assert committed decks' DUT includes resolve to checked-in files
- **PR #577**: refactor(sim): give the smoke renderer explicit banner and DUT include inputs
- **PR #574**: chore(loom): resync installed Loom to v0.20.103
- **PR #572**: fix: make the klt pin hints resolve signoff/klt-version where they appear
- **PR #571**: refactor: emit the flat-block LVS request from one shared shell helper
- **PR #568**: refactor(signoff): re-pin every manifest citation from the cited file in regenerate.sh
- **PR #567**: feat(sim): measure macro pin timing for the 1RW SRAM Liberty tables
- **Issue #582** (closed): Share KLT report corner indexing between access power and macro timing
- **Issue #578** (closed): Assert each generated SPICE deck's DUT include resolves to a checked-in file
- **Issue #576** (closed): Remove rendered SPICE parsing from the access-power generator
- **Issue #569** (closed): Share the inline LVS request for five flat layout blocks
- **Issue #566** (closed): Fix klayout-tools pin examples and missing-tool install hints
- **Issue #565** (closed): regenerate.sh re-pins only 5 of the 11 manifest citations; one pass over each cited file's own provenance.input.content_hash removes the hand re-pin (item 5, 3d52ee97)
- **Issue #562** (closed): Give the klayout-tools version pin one owner: 12 hand-synced literals in 9 files, split once already
- **Issue #477** (closed): Remove mint_records.py corner subcommand: unused alias over mint_corner_records
- **Issue #199** (closed): Generate LEF abstract of the full 1RW macro interface
- **PR #564**: refactor: give the klayout-tools pin one owner, signoff/klt-version
- **PR #563**: chore(loom): resync installed Loom to v0.20.101

### 2026-12-06

- **PR #561**: refactor(sim): remove the unused mint_records.py corner subcommand
- **PR #560**: feat(views): generate the full-macro sram_256x32 LEF abstract
- **Issue #201** (closed): Draw 1RW macro periphery and macro-level GDS with ratified pins
- **Issue #252** (closed): Consolidate duplicated layout-generator helpers (_load, save_options)
- **Issue #206** (closed): Assemble macro-level GDS with ratified pins; macro DRC and LVS
- **PR #558**: feat: macro-level LVS with the bitcell kept hierarchical

### 2026-12-05

- **PR #556**: chore(loom): resync installed Loom to v0.20.92
- **PR #553**: chore(loom): resync installed Loom to v0.20.87

### 2026-12-04

- **Issue #554** (closed): Remove stale extraction and yield status from the characterization report
- **PR #555**: docs: clarify netlist provenance and yield criteria in the T1 report

### 2026-12-03

- **PR #549**: fix: keep the deck-adapter full-grid test fixture inside its temp directory
- **Issue #547** (closed): Keep the full-grid deck test fixture inside its temporary directory
- **PR #540**: chore(sim): retire deck-mode parity comparator and MC_SAMPLE_SETS
- **Issue #476** (closed): Retire sim/lib/parity_compare.py and test_parity_compare.py after #230/#272 (~2,215 LOC)
- **PR #539**: fix: preserve raw write-margin PEX reports
- **Issue #538** (closed): Remove obsolete pdk.root rewrite from write-margin PEX DUT generator

### 2026-12-02

- **PR #536**: docs(ci): derive raw-log exceptions in evidence-format message from allowlist
- **Issue #533** (closed): Remove stale copies of the evidence-format log allowlist
- **PR #529**: Bump Repo Skills 0.26.1 -> 0.27.3
- **PR #530**: fix(sim): reject reused MC record IDs before writing artifacts
- **Issue #528** (closed): Reject reused Monte Carlo record IDs before writing campaign artifacts

### 2026-12-01

- **PR #516**: chore(loom): resync installed Loom to v0.20.59
- **PR #522**: refactor(sim): one OPS-walking corner grader in klt_bench for smoke.py and pulse.py
- **Issue #521** (closed): Consolidate the duplicated OPS-walking corner grader in smoke.py and pulse.py into klt_bench.py (#388 residual)

### 2026-11-30

- **PR #519**: refactor(layout): load bitcell via load_module, drop generator shims
- **Issue #518** (closed): Finish decoupling layout generators onto layout/common.py and engine.py (follow-up to #330/#505)
- **PR #513**: chore: resync installed Loom surfaces

### 2026-11-26

- **PR #510**: fix: ignore Loom account-ranking caches
- **Issue #481** (closed): gitignore the daemon-owned .loom/account-ranking.* runtime cache (trips check-main-clean)
- **Issue #343** (closed): Set guide.docsMaintenance debounce windows: 64% of merged PRs (75/116 in 30 days) are Guide doc-maintenance

### 2026-11-25

- **PR #506**: refactor(layout): extract shared periphery engine, pass ncols explicitly
- **PR #508**: sim(pex): regenerate access-time evidence at klt report schema 2
- **Issue #505** (closed): Extract shared periphery layout engine from layout/periphery/column/generate.py
- **Issue #498** (closed): Regenerate the access-time PEX evidence under klt report schema 2

### 2026-11-24

- **PR #507**: test(ci): pin generate.sh flag-dispatch contract under stubbed tools
- **PR #502**: refactor: dedupe flat-block checks and fix flag dispatch in report generator
- **PR #503**: layout: remove dead Macro.route_m3_m2 and inert statement in wire
- **Issue #504** (closed): No regression guard for layout/reports/generate.sh's flag-dispatch contract
- **Issue #500** (closed): Simplify layout/reports/generate.sh: deduplicate PDK pin check, flat-block DRC/extract/LVS, and fix flag dispatch
- **Issue #501** (closed): Remove dead Macro.route_m3_m2 and no-op statement in Macro.wire
- **PR #497**: fix: drop obsolete DUT-path rewrite from access-time PEX generator
- **PR #496**: refactor(sim): enforce RECORD_CLAIMS unit coverage at import
- **PR #495**: test: cover mixed duplicate IDs in Monte Carlo reports
- **PR #491**: refactor(sim): make signoff family classification total and unit formatting a checked table
- **Issue #493** (closed): Unit formatting is a checked table in the renderer only: generate_report.py keeps the silent ternary, and no check covers the unit set
- **Issue #492** (closed): Remove the obsolete DUT path rewrite from access-time PEX reports
- **Issue #490** (closed): BOUNDED_FAMILIES and fmt_value are the last two silent lockstep edits with RECORD_CLAIMS in render_signoff_table
- **Issue #486** (closed): Pin the MC-side None-id duplicate-unit case in test_deck_adapter.py
- **PR #489**: refactor(sim): derive signoff table header from RECORD_CLAIMS
- **PR #487**: refactor: drive all three evidence renderers from RECORD_CLAIMS
- **PR #485**: refactor(sim): deduplicate staging and coverage helpers in deck_adapter
- **Issue #488** (closed): render_signoff_table's per-corner table header and FAMILY_LABELS loops still need lockstep edits with RECORD_CLAIMS
- **Issue #479** (closed): Consolidate duplicated RECORD_CLAIMS tables and 5-family unrolling across render_signoff_table, mint_sim_envelope, and generate_report
- **Issue #482** (closed): Deduplicate deterministic and MC staging, coverage, and reduction helpers in sim/lib/deck_adapter.py
- **PR #480**: refactor: consolidate layer registration and Via2/Metal3 constants into layout/common.py
- **Issue #475** (closed): Consolidate layer registration + Metal3/Via2 constants into layout/common.py (follow-up to #330)

### 2026-11-23

- **PR #472**: layout: consolidate duplicated generator helpers into layout/common.py
- **Issue #330** (closed): Consolidate duplicated layout-generator helpers (_load, save_options, nm) into layout/common.py

### 2026-11-20

- **PR #470**: views: add behavioural sram_256x32 Verilog model, self-checking Icarus bench and pin-guard Verilog leg
- **Issue #468** (closed): Publish a behavioural Verilog model of sram_256x32 (functional only, no timing) for consumers' simulation

### 2026-11-19

- **PR #462**: docs: flag design/README.md and sim/README.md as hash-pinned by their T1 wrappers
- **Issue #461** (closed): Two more pinned ordinary-markdown files (design/README.md, sim/README.md) still carry no pin warning

### 2026-11-18

- **PR #460**: docs: flag ci.yml as hash-pinned by the T1 item-10 attestation
- **Issue #459** (closed): ci.yml is pinned by the T1 item-10 attestation, but nothing says so before you edit it (2nd recurrence)
- **PR #458**: ci: add merge_group trigger so the merge queue can report required checks
- **Issue #457** (closed): Merge queue: add the merge_group trigger to the required-check workflow(s)
- **PR #455**: fix: pdk_identity() fail-closed on a drifted PDK revision (propagate sourced exit status)
- **Issue #454** (closed): sim: pdk_identity() does not fail closed on a drifted PDK revision (sourced exit status is discarded)
- **PR #453**: sim: make mint_corner_records the single corner-record minter
- **Issue #452** (closed): Consolidate duplicated corner-record minters in sim/lib (mint_records vs mint_corner_records)

### 2026-11-17

- **PR #449**: sim: refuse report-declared stream paths escaping the outdir in unit_stream_relpath
- **PR #446**: sim: re-qualify reference sim records under the f6eeac7 PDK pin (new records, Supersedes)
- **Issue #448** (closed): Minter/grader resolve report-declared stream paths with no outdir containment check
- **Issue #272** (closed): Re-qualify reference sim records under open_pdks f6eeac7 (new records, Supersedes)
- **PR #447**: fix: resolve minter unit streams from the report's declared paths
- **PR #445**: docs(pex): point write-margin status cell at deck-mode regeneration path
- **PR #443**: docs(sim): finish the run_corner_sweep.sh tense cleanup in deck_adapter and snm_extract
- **PR #442**: sim: port the pex write-margin legs to deck mode with a record minter
- **PR #440**: docs(sim): sweep the stale run_corner_sweep.sh prose left by the #230 cutover
- **PR #438**: Retire the local sim grid launchers at the deck-mode cutover
- **Issue #444** (closed): sim: mint_corner_records.py hardcodes <corner>/stdout.bin instead of the report's declared stream paths
- **Issue #441** (closed): Residual present-tense run_corner_sweep.sh prose in deck_adapter.py and snm_extract.py (outside #439's enumerated set)
- **Issue #439** (closed): Sweep the stale run_corner_sweep.sh prose left in live sim/lib files after the #230 cutover
- **Issue #230** (closed): Retire hand-rolled local ngspice corner/MC grid launchers in favour of klt sim
- **PR #435**: docs: record the pinned hs a environment ruling and annotate the unpinned 2026-09-21 MC sample-sets
- **PR #434**: chore(loom): resync installed Loom to v0.19.1306
- **PR #433**: refactor: remove dead solve_inverse helper and its test-only caller
- **PR #414**: docs(ci): name array-schematics in attestation and fix harness test locations
- **Issue #421** (closed): Remove dead solve_inverse from sim/lib/snm_extract.py (test-only caller)
- **Issue #389** (closed): Decide which ngspice environment future sim campaigns standardize on (deterministic 'hs a' vs unpinned MC)
- **Issue #379** (closed): ci.yml header and repo-hygiene attestation prose: two residual accuracy gaps (1 of 5 jobs unnamed; harness suites not all under sim/lib/)
- **PR #431**: docs: state corners[].result_lines as a required clause in the deck-parity tree listing
- **PR #430**: fix: mc-reduce fails closed on deck-bytes drift
- **PR #426**: docs: exempt the full-grid receipt from the corners[].result_lines clause only
- **Issue #429** (closed): deck-parity README's directory-tree listing still states corners[].result_lines as a property of committed deterministic receipts
- **Issue #400** (closed): Committed-bytes rule's corners[].result_lines clause is satisfied by zero committed deterministic receipts
- **Issue #373** (closed): deck_adapter mc-reduce: the MC path never checks composed_deck_sha256, so MC receipts have no deck-bytes-unchanged check at all
- **PR #425**: refactor: single-owner klt request skeleton and Q-word grading for the three macro-netlist benches
- **Issue #423** (closed): ungated_receipt_headings docstring asserts a false fence invariant (and hides a fenced-example hard error)
- **PR #424**: fix: correct fenced-row slot invariant in ungated_receipt_headings docstring
- **Issue #420** (closed): Evidence gate: ungated-receipt-table warning misreads a fenced `| File | What |` row as a second table
- **PR #422**: fix: skip fenced "| File | What |" rows in the ungated-receipt warning
- **Issue #415** (closed): Ungated-receipt-table warning text misdescribes the newly-surfaced second-table shape
- **PR #419**: fix: name the second-table cause in the ungated-receipt warning
- **Issue #392** (closed): Four committed sim/pex/*/testbench/tb_* benches are pinned by no signoff wrapper
- **PR #418**: fix: pin the four nested sim/pex testbenches, widen the item-9 gate to any depth
- **Issue #388** (closed): Consolidate duplicated klt request skeleton and Q-word grading across smoke, access-power, min-clock-pulse benches

### 2026-11-16

- **PR #384**: chore(loom): resync installed Loom to v0.19.1302
- **PR #349**: config: widen Guide doc-maintenance debounce windows to 6h/12h
- **PR #413**: fix: decide ungated-table warning from the receipt parser's own walk
- **Issue #408** (closed): Evidence gate: ungated-receipt-table warning's nearest-heading scan diverges from parse_files_tables in two measured shapes
- **PR #336**: ci: run the evidence-format check once, in its own job only
- **Issue #332** (closed): Remove the duplicated evidence-format CI run and the stale 'nothing has landed yet' scaffolding framing
- **PR #411**: docs(sim): state the min-clock-pulse OPS table is imported, not copied
- **Issue #406** (closed): Stale docstring: test_min_clock_pulse.py OPSVerbatimTest still says 'copied verbatim'
- **PR #409**: fix(sim): name both reports and omit empty halves in grade-set corner-set error
- **Issue #403** (closed): grade-set: cross-report corner-set error names the wrong report when the short one is first, and prints empty halves
- **PR #407**: ci: report receipt files-table gate coverage, warn on ungated receipt tables
- **Issue #372** (closed): Evidence gate: receipt "Files in" coverage is invisible — a receipt with no matching table heading is silently ungated
- **PR #405**: refactor(sim): import smoke.py stimulus into pulse.py instead of copying
- **Issue #394** (closed): Dedupe pulse.py's copied smoke.py stimulus/testbench code (~50-110 LOC)
- **PR #402**: reports: guard --print templates like --set-format, naming the committed report
- **Issue #393** (closed): commit_report.py: --print templates are unguarded, so a malformed one tracebacks AFTER out.json is already committed
- **PR #401**: fix: grade-set completeness becomes a set test; validate before printing
- **PR #398**: docs: scope deck-parity committed-bytes rule to reduce output, relabel byte figure as raw text
- **Issue #382** (closed): sim: grade-set completeness is a distinct count, not a set — an off-grid variant can substitute for an omitted grid point
- **Issue #381** (closed): Amended committed-bytes rule: MC receipts carry no preserved RESULT: lines, and the stated byte cost measures raw line text rather than committed growth
- **PR #395**: ci: gate the item-9 testbench attestation on what sim/ ships
- **PR #391**: reports: catch TypeError and AttributeError in --set-format template failures
- **PR #387**: fix: label MC |delta| distribution stats from summary["unit"]
- **PR #367**: ci: add repo-hygiene gate bounding tracked blob size, binary type, venv paths
- **PR #366**: ci: resolve receipt "Files in" table entries against committed bytes
- **PR #386**: feat(sim): full 9-corner MC deck-mode parity receipt, 13,680 units, with pin-attributed negative-control finding
- **PR #383**: reports: template _note counts via --set-format; lint failures name the raw input
- **PR #380**: docs: index the spiceinit-pin receipt in deck-parity README and link the now-landed unpinned receipt
- **PR #377**: fix: label metric deltas with each family's unit from RECORD_CLAIMS
- **PR #375**: fix: grade-set counts distinct variant tags and rejects a repeated report
- **PR #374**: feat: preserve matched RESULT: lines per corner in deck_adapter reduce
- **Issue #385** (closed): commit_report.py: --set-format does not catch TypeError, so a list-subscript template tracebacks instead of naming the field
- **Issue #378** (closed): render_mc_markdown still hardcodes "V" on the per-sample |delta| distribution lines
- **Issue #361** (closed): No CI guard against an accidentally committed venv / vendored binary tree
- **Issue #357** (closed): Signoff T1 item 9 attests a named testbench set that now omits sim/access-power/testbench/tb_access_power.klt.spice
- **Issue #356** (closed): check-evidence-format.sh does not verify that a receipt's cited artifact files exist
- **Issue #371** (closed): commit_report.py: three small follow-ups from the #340 review (templated --set, lint-failure diagnostic, README scoping)
- **Issue #370** (closed): sim/deck-parity: index the spiceinit-pin receipt and drop its now-stale "not on main yet" note
- **Issue #365** (closed): sim: grade-set's variant-completeness guard counts occurrences, not distinct grid points
- **Issue #360** (closed): Full-grid deck-parity receipts commit no raw RESULT: lines, so the RESULT:-family exact-match claim is not re-derivable from committed bytes
- **Issue #359** (closed): parity_compare.py hardcodes "V" as the unit for every metric delta, mislabelling the access-time families

### 2026-11-15

- **PR #369**: fix: fail closed when a request lacks composed_deck_sha256
- **PR #364**: feat(sim): first live Monte Carlo deck-mode parity receipt, 3 families x 2 corners
- **PR #346**: feat(sim): pin the ngspice environment via a staged run-directory .spiceinit
- **PR #344**: refactor(reports): one guarded scrub path for every committed klt report
- **Issue #362** (closed): deck_adapter: expected_from_request silently returns no composed_deck_sha256, re-opening the fail-open one level up
- **Issue #340** (closed): Collapse layout/reports/generate.sh's ten inline python3 -c scrub blocks into one helper, guarded by klt env-provenance scan
- **Issue #338** (closed): Pin ngspice compatibility mode in deck-mode requests instead of inheriting the executing host's .spiceinit
- **PR #363**: feat(layout): mint the 64 x 128 array DRC/extract/LVS report trio under the pinned klt
- **PR #358**: fix: fail closed on unreported deck_sha256 in reduce_report
- **PR #355**: sim: full-grid deck-mode parity receipt, 27 corners x 5 families, via mechanical parity_compare
- **PR #354**: refactor: derive the repo root via find_repo_root() at the last five fixed-depth sites
- **PR #352**: fix: drop dead spacing_of() stub from the macro generator
- **PR #351**: data: measure minimum clock pulse width per corner on the macro bench (#328)
- **PR #350**: sim: dynamic access energy per read/write cycle on the macro netlist, 27 corners
- **PR #348**: build: remove dead worktree:return npm script entry
- **Issue #347** (closed): deck_adapter reduce: a unit that omits deck_sha256 silently passes the deck-bytes-unchanged check
- **Issue #345** (closed): deck_adapter.reduce_report() inlines the RESULT:/RESULT-ERROR: grammar its own module already re-exports
- **Issue #342** (closed): Remove the dead spacing_of() stub in layout/macro/generate.py: no callers, and wrong for M1 and vias
- **Issue #337** (closed): Adopt sim/lib/repo_root.py at the 5 sites still hand-rolling a fixed-depth repo root
- **Issue #335** (closed): Remove dead npm script worktree:return — its target was deleted by a Loom resync
- **Issue #329** (closed): sim: dynamic power per read and write access on the macro-smoke netlist, 27 corners
- **Issue #328** (closed): sim: minimum clock pulse bench on the macro-smoke netlist over the 27 corners
- **Issue #327** (closed): Commit DRC and LVS reports for the 64 x 128 array the macro is built on
- **PR #339**: sim: record the fleet deck-mode parity receipt at tt_25c_3.30v and bound build/reduce to a corner subset

### 2026-11-14

- **PR #334**: feat(layout): land the sram_256x32 macro GDS, pin check and macro DRC report
- **PR #333**: refactor(sim): give the ratified corner matrix a single owner in sim/lib
- **PR #325**: docs: roadmap as of 2026-11-13
- **Issue #331** (closed): Give the ratified 27-corner matrix a single owner: 4 copies, 3 unguarded
- **Issue #326** (closed): Land the macro GDS, pin check and macro DRC report (split from #247; LVS stays there)

### 2026-11-13

- **Issue #118** (closed): Champion: Merge-Risk Hold Digest

### 2026-11-12

- **PR #321**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-08

- **PR #317**: fix(sim): record report-relative samples path in klt yield reports
- **Issue #160** (closed): T1 item 6: make the klt yield report's samples path resolve from any working directory

### 2026-11-07

- **PR #313**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #311**: sim: add bitcell standby-leakage bench with 27-corner klt sim record
- **Issue #310** (closed): sim: add a klt sim bitcell standby-leakage bench over the 27 corners (recorded Power row)

### 2026-11-04

- **PR #294**: docs(spec): record area, min clock pulse and power as no-threshold rows
- **Issue #293** (closed): spec: no area, min-clock-pulse or power rows in spec/sram.md

### 2026-11-03

- **PR #306**: ci: run check_macro_pins.py from the array-schematics drift gate
- **Issue #304** (closed): check_macro_pins.py is documented as a guard but never runs: wire it into CI or delete it

### 2026-11-01

- **PR #300**: refactor: share router A* search, override only the heuristic in FastRouter
- **Issue #299** (closed): Dedupe FastRouter._search: ~50-line copy of the column A* router differing only in heuristic
- **PR #273**: chore(pdk): default remaining scripts to ~/.ciel and add dated re-pin entries
- **Issue #173** (closed): Re-pin open_pdks to f6eeac7 (ciel) — fleet retires volare c6d73a3

### 2026-10-31

- **PR #296**: Bump Repo Skills 0.24.7 -> 0.25.1

