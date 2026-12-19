==============
Anomalies Page
==============

Overview
========

The page shows the anomalies detected from the start of data collection
through the current day.

The page has three widgets:

#. `Sunburst Builder`_ -- a modal for building a sunburst chart from the
   features, in an order chosen by the user.
#. `Donut Charts`_ -- anomalies broken down by a single feature.
#. `Year-to-Date Line Graphs`_ -- the year-to-date values for each donut
   chart.

Features
========

Each anomaly is described by seven features. The table shows which
widgets use each feature.

.. list-table::
   :header-rows: 1

   * - Feature
     - Sunburst
     - Donut chart
     - Line graph
   * - VAR_CT
     - Yes
     - Yes
     - Yes
   * - VAR_GW
     - Yes
     - No
     - No
   * - VAR_SL
     - Yes
     - Yes
     - Yes
   * - VAR_DOW
     - Yes
     - Yes
     - Yes
   * - VAR_ST
     - Yes
     - Yes
     - Yes
   * - VAR_PN
     - Yes
     - No
     - No
   * - VAR_DT
     - Yes
     - No
     - No

Widgets
=======

Sunburst Builder
----------------

A modal in which the user builds a sunburst chart of the anomalies. The
modal is opened with the button labelled "interactive detailed donut
chart".

- The user selects any of the seven features: VAR_CT, VAR_GW, VAR_SL,
  VAR_DOW, VAR_ST, VAR_PN and VAR_DT.
- The user sets the order of the selected features.
- The order sets the rings of the sunburst. The first feature is the
  innermost ring, and each following feature is the next ring out.
- Each segment is sized by its number of anomalies.

Donut Charts
------------

Four donut charts, one for each of these features:

- VAR_ST
- VAR_CT
- VAR_SL
- VAR_DOW

Each donut chart shows how the anomalies are divided among the values of
its feature. The charts cover the full period of the page, from the
start of data collection through the current day.

Year-to-Date Line Graphs
------------------------

Four line graphs, one for each donut chart:

- VAR_ST
- VAR_CT
- VAR_SL
- VAR_DOW

Each line graph gives the year-to-date values for its donut chart, from
the first day of the current year through the current day. The values
are daily. A graph has one line for each value of its feature.

Interaction
===========

All charts are Plotly charts and provide the standard Plotly features:

- Hovering over a segment or a point shows its values.
- Clicking a legend entry hides or shows that entry. Double-clicking a
  legend entry shows that entry alone.
- Clicking a sunburst segment makes it the centre of the chart. Clicking
  the centre moves back up one level.
- Dragging on a line graph zooms in. Double-clicking the graph resets
  the axes.
- The mode bar gives zoom, pan, reset and download-as-image controls.
