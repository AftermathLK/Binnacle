// Export the same ordered samples that playback loaded through Home Assistant.
import { esc } from "./map.js";

// Core reports microseconds. Date alone truncates the fractional milliseconds.
function utc(seconds) {
  const micros = Math.round(seconds * 1e6);
  const whole = Math.floor(micros / 1e6);
  const fraction = String(micros % 1e6).padStart(6, "0");
  return new Date(whole * 1000).toISOString().replace(".000Z", `.${fraction}Z`);
}

function summary(trip) {
  return {
    trip_id: trip.id,
    origin: trip.origin,
    destination: trip.destination,
    start_time: utc(trip.start),
    end_time: utc(trip.last),
    duration_s: trip.duration,
    distance_m: trip.distance,
    average_speed_mps: trip.average,
    max_speed_mps: trip.maximum,
    end_reason: trip.reason,
    heading_home: trip.heading_home,
  };
}

function geojson(name, metadata, points) {
  const coordinates = points.map(([, lat, lon]) => [lon, lat]);
  return JSON.stringify({
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        properties: {
          name,
          ...metadata,
          coordTimes: points.map(([time]) => utc(time)),
          speeds_mps: points.map((p) => p[3]),
        },
        geometry:
          coordinates.length === 1
            ? { type: "Point", coordinates: coordinates[0] }
            : { type: "LineString", coordinates },
      },
    ],
  });
}

// XML 1.0 excludes control characters even when the text is escaped.
const xml = (value) =>
  esc(value).replace(/[^\t\n\r\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, "�");

// GPX coordinates are xsd:decimal, which disallows exponential notation.
function decimal(value) {
  const [digits, exponent] = String(Math.abs(value)).split("e-");
  if (!exponent) return String(value);
  return (value < 0 ? "-" : "") + "0." + "0".repeat(Number(exponent) - 1) + digits.replace(".", "");
}

function gpx(name, metadata, points) {
  const fields = Object.entries(metadata)
    .filter(([, value]) => value != null)
    .map(([key, value]) => `<bn:${key}>${xml(value)}</bn:${key}>`)
    .join("");
  const track = points.map(
    ([time, lat, lon, speed]) =>
      `<trkpt lat="${decimal(lat)}" lon="${decimal(lon === 180 ? -180 : lon)}"><time>${utc(time)}</time>` +
      `<extensions><gpxtpx:TrackPointExtension><gpxtpx:speed>${decimal(speed)}</gpxtpx:speed>` +
      `</gpxtpx:TrackPointExtension></extensions></trkpt>`,
  );
  return `<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="Binnacle" xmlns="http://www.topografix.com/GPX/1/1"
     xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v2"
     xmlns:bn="https://github.com/AftermathLK/Binnacle/gpx/1">
  <metadata><name>${xml(name)}</name><time>${metadata.start_time}</time></metadata>
  <trk>
    <name>${xml(name)}</name>
    <desc>${metadata.distance_m} m in ${metadata.duration_s} s. Average ${metadata.average_speed_mps} m/s. Maximum ${metadata.max_speed_mps} m/s.</desc>
    <extensions><bn:summary>${fields}</bn:summary></extensions>
    <trkseg>
${track.join("\n")}
    </trkseg>
  </trk>
</gpx>
`;
}

export function downloadTrip(trip, points, format) {
  const metadata = summary(trip);
  const name = `${trip.origin} → ${trip.destination || (trip.reason === "paused" ? "Tracking paused" : "Signal lost")}`;
  const isGpx = format === "gpx";
  const text = isGpx ? gpx(name, metadata, points) : geojson(name, metadata, points);
  const type = isGpx ? "application/gpx+xml" : "application/geo+json";
  const link = document.createElement("a");
  link.download = `binnacle-${metadata.start_time.replaceAll(":", "-")}.${format}`;
  const url = URL.createObjectURL(new Blob([text], { type }));
  try {
    link.href = url;
    document.body.append(link);
    link.click();
  } finally {
    link.remove();
    // Give the browser time to consume the object URL before releasing it.
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
}
