begin;

create table public.coffee_health_records (
  person_id integer primary key,
  age smallint not null
    constraint coffee_health_records_age_check check (age between 18 and 125),
  gender text
    constraint coffee_health_records_gender_check check (gender in ('Male', 'Female', 'Other')),
  country text
    constraint coffee_health_records_country_check check (
      -- Use the Unicode White_Space set so padding checks do not depend on the locale.
      country <> '' and country = btrim(
        country,
        U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005'
          || U&'\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000'
      )
    ),
  coffee_intake numeric not null
    constraint coffee_health_records_coffee_intake_check check (coffee_intake between 0 and 30),
  caffeine_mg numeric
    constraint coffee_health_records_caffeine_mg_check check (caffeine_mg between 0 and 5000),
  sleep_hours numeric
    constraint coffee_health_records_sleep_hours_check check (sleep_hours between 0 and 24),
  sleep_quality text
    constraint coffee_health_records_sleep_quality_check check (
      sleep_quality in ('Poor', 'Fair', 'Good', 'Excellent')
    ),
  bmi numeric
    constraint coffee_health_records_bmi_check check (bmi > 0 and bmi <= 150),
  heart_rate smallint
    constraint coffee_health_records_heart_rate_check check (heart_rate between 1 and 250),
  stress_level text
    constraint coffee_health_records_stress_level_check check (stress_level in ('Low', 'Medium', 'High')),
  physical_activity_hours numeric
    constraint coffee_health_records_physical_activity_hours_check check (
      physical_activity_hours between 0 and 168
    ),
  health_issues text
    constraint coffee_health_records_health_issues_check check (
      health_issues in ('None', 'Mild', 'Moderate', 'Severe')
    ),
  occupation text
    constraint coffee_health_records_occupation_check check (
      occupation in ('Office', 'Healthcare', 'Service', 'Student', 'Other')
    ),
  smoking boolean,
  alcohol_consumption boolean
);

create index coffee_health_records_country_person_id_idx
  on public.coffee_health_records using btree (country, person_id);

commit;
