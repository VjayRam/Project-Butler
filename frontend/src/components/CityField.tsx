import { useEffect, useState } from "react";
import { getCitiesForLocation, OTHER_CITY_OPTION } from "../lib/cities";
import SelectDropdown from "./SelectDropdown";

interface CityFieldProps {
  id?: string;
  location: string;
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
}

export default function CityField({ id, location, value, onChange, required }: CityFieldProps) {
  const cities = getCitiesForLocation(location);
  const [manualEntry, setManualEntry] = useState(cities.length === 0 || !cities.includes(value));

  useEffect(() => {
    // Location changed: the previously selected city no longer applies.
    onChange("");
    setManualEntry(getCitiesForLocation(location).length === 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location]);

  if (cities.length === 0 || manualEntry) {
    return (
      <div className="city-field">
        <input
          id={id}
          type="text"
          placeholder="City"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          required={required}
        />
        {cities.length > 0 && (
          <button
            type="button"
            className="city-field__back-link"
            onClick={() => {
              setManualEntry(false);
              onChange("");
            }}
          >
            Choose from list instead
          </button>
        )}
      </div>
    );
  }

  return (
    <SelectDropdown
      id={id}
      placeholder="Select city"
      value={value}
      onChange={(next) => {
        if (next === OTHER_CITY_OPTION) {
          setManualEntry(true);
          onChange("");
        } else {
          onChange(next);
        }
      }}
      options={[
        ...cities.map((city) => ({ value: city, label: city })),
        { value: OTHER_CITY_OPTION, label: "Other / not listed" },
      ]}
    />
  );
}
