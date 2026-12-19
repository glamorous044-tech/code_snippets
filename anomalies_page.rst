==============
Anomalies Page
==============

Overview
========

The page reports the anomalies detected in the collected data. It has
four tabs, in this order:

#. `Weekly Alerts Tab`_ -- the anomalies detected from the start of data
   collection through the current day, aggregated by week.
#. `Daily Alert Tab`_ -- the anomalies for a specific date, with the
   year-to-date values through that date.
#. `Email Archive Tab`_ -- the archive of the daily email alerts, by
   date.
#. `Data Monitor Tab`_ -- information about the sources that provide the
   data.

Features
========

Each anomaly is described by seven features. The table shows which
widgets use each feature.

.. list-table::
   :header-rows: 1

   * - Feature
     - Weekly sunburst
     - Weekly donut chart and line graph
     - Daily donut chart and line graph
     - Data monitor
   * - VAR_CT
     - Yes
     - Yes
     - Yes
     - No
   * - VAR_GW
     - Yes
     - No
     - No
     - No
   * - VAR_SL
     - Yes
     - Yes
     - Yes
     - No
   * - VAR_DOW
     - Yes
     - Yes
     - No
     - No
   * - VAR_ST
     - Yes
     - Yes
     - Yes
     - Yes
   * - VAR_PN
     - Yes
     - No
     - No
     - No
   * - VAR_DT
     - Yes
     - No
     - No
     - No

The daily alert tab also has a donut chart and a line graph of the total
for the day, broken down into normal and anomaly. This is not one of the
seven features.

Weekly Alerts Tab
=================

The tab shows the anomalies detected from the start of data collection
through the current day. The daily values are aggregated into weekly
values, so the charts are by the week.

The tab has three widgets: the sunburst builder, the donut charts and
the year-to-date line graphs.

Sunburst Builder
----------------

A modal in which the user builds a sunburst chart of the anomalies. The
modal is opened with the button labeled "interactive detailed donut
chart".

- The user selects any of the seven features: VAR_CT, VAR_GW, VAR_SL,
  VAR_DOW, VAR_ST, VAR_PN and VAR_DT.
- The user sets the order of the selected features.
- The order sets the rings of the sunburst. The first feature is the
  innermost ring, and each following feature is the next ring out.
- Each segment is sized by its number of anomalies.

The features are chosen in a multiple select.

.. figure:: /images/donut_select1.png
   :alt: The multiple select of the sunburst builder

   The multiple select for choosing the features.

.. figure:: /images/donut_display1.png
   :alt: A freshly loaded sunburst chart

   An example of a freshly loaded chart.

Clicking a leaf expands that part of the chart.

.. figure:: /images/donut_zoom1.png
   :alt: A sunburst chart expanded after a click on a leaf

   The chart expanded after a click on a leaf.

Weekly Donut Charts
-------------------

Four donut charts, one for each of these features:

- VAR_ST
- VAR_CT
- VAR_SL
- VAR_DOW

Each donut chart shows the anomalies per week, divided among the values
of its feature.

.. figure:: /images/donut2.png
   :alt: An example donut chart

   An example donut chart.

Weekly Year-to-Date Line Graphs
-------------------------------

Four line graphs, one for each donut chart:

- VAR_ST
- VAR_CT
- VAR_SL
- VAR_DOW

Each line graph gives the year-to-date values for its donut chart, from
the first day of the current year through the current day. The values
are weekly. A graph has one line for each value of its feature.

Daily Alert Tab
===============

The tab shows the anomalies for a specific date and the year-to-date
values through that date. The user enters the date in the form
yyyy-mm-dd.

The tab has two widgets: the donut charts and the year-to-date line
graphs. It has no sunburst builder.

Daily Donut Charts
------------------

Four donut charts:

- VAR_ST
- VAR_CT
- VAR_SL
- Total for the day, broken down into normal and anomaly

Each of the first three charts shows how the anomalies of the date are
divided among the values of its feature. The fourth chart shows the
total for the date, broken down into normal and anomaly. It takes the
place of the VAR_DOW chart of the weekly alerts tab.

Daily Year-to-Date Line Graphs
------------------------------

Four line graphs, one for each donut chart:

- VAR_ST
- VAR_CT
- VAR_SL
- Total for the day, broken down into normal and anomaly

Each line graph gives the year-to-date values for its donut chart, from
January 1 of the year of the date through the date. The values are
daily. A graph has one line for each segment of its donut chart.

Email Archive Tab
=================

The tab holds the archive of the daily email alerts. The alerts are
listed by date.

Data Monitor Tab
================

The tab gives information about the sources that provide the data. The
information is by number of files ingested and by VAR_ST.

Interaction
===========

All charts are Plotly charts and provide the standard Plotly features:

- Hovering over a segment or a point shows its values.
- Clicking a legend entry hides or shows that entry. Double-clicking a
  legend entry shows that entry alone.
- Clicking a sunburst segment makes it the center of the chart. Clicking
  the center moves back up one level.
- Dragging on a line graph zooms in. Double-clicking the graph resets
  the axes.
- The mode bar gives zoom, pan, reset and download-as-image controls.

Donut Chart Mouseover
---------------------

Hovering over a segment of a donut chart shows four values, in this
order:

#. The ratio of anomalies.
#. The percent of anomalies for the category in all data.
#. The percentage of the total anomalies.
#. The percent of the parent, where relevant.

.. figure:: /images/donut_mo.png
   :alt: Mouseover values of a donut chart

   The mouseover values of a donut chart.

Donut Chart Click
-----------------

Clicking a segment that has subcategories makes that segment the center
of the chart and shows its subcategories. Clicking the center moves back
up one level.

.. figure:: /images/donut_click.png
   :alt: A donut chart after a click on a segment with subcategories

   A donut chart after a click on a segment that has subcategories.
