//! Education and the credentials careers ask for. Tuition and durations are estimates for
//! Ukraine in 2019, not measured data.

use crate::model::Study;

pub struct Program {
    pub id: &'static str,
    pub title_ru: &'static str,
    /// 0 course, 1 vocational college, 2 bachelor, 3 master, 4 doctorate
    pub level: u8,
    pub months: u32,
    /// Tuition for a year, in base-year UAH.
    pub tuition_year_uah: f64,
    pub min_age: u32,
    pub skill_bonus: f32,
}

pub const PROGRAMS: [Program; 5] = [
    Program { id: "course", title_ru: "курсы", level: 0, months: 3, tuition_year_uah: 24_000.0, min_age: 16, skill_bonus: 4.0 },
    Program { id: "vocational", title_ru: "колледж", level: 1, months: 24, tuition_year_uah: 15_000.0, min_age: 15, skill_bonus: 8.0 },
    Program { id: "bachelor", title_ru: "бакалавриат", level: 2, months: 48, tuition_year_uah: 32_000.0, min_age: 17, skill_bonus: 12.0 },
    Program { id: "master", title_ru: "магистратура", level: 3, months: 24, tuition_year_uah: 40_000.0, min_age: 21, skill_bonus: 8.0 },
    Program { id: "phd", title_ru: "аспирантура", level: 4, months: 36, tuition_year_uah: 20_000.0, min_age: 23, skill_bonus: 6.0 },
];

pub fn program(id: &str) -> Option<&'static Program> {
    let id = id.trim().to_lowercase();
    PROGRAMS.iter().find(|p| p.id == id).or_else(|| {
        // Free wording: "university" is a bachelor's, "mba" a master's, "language course" a course.
        match id.as_str() {
            "university" | "college" | "degree" | "bachelors" | "bachelor's" => PROGRAMS.iter().find(|p| p.id == "bachelor"),
            "mba" | "masters" | "master's" => PROGRAMS.iter().find(|p| p.id == "master"),
            "doctorate" | "phd_program" => PROGRAMS.iter().find(|p| p.id == "phd"),
            s if s.contains("course") || s.contains("bootcamp") || s.contains("training") => PROGRAMS.iter().find(|p| p.id == "course"),
            _ => None,
        }
    })
}

/// The lowest level of education a profession asks for (0 = nothing).
pub fn required_level(profession: &str) -> u8 {
    match profession {
        "doctor" | "dentist" | "pharmacist" | "lawyer" => 2,
        "university_lecturer" => 3,
        "engineer" | "teacher" | "accountant" | "bank_clerk" | "civil_servant" | "kindergarten_worker" | "nurse" | "police_officer" => 1,
        _ => 0,
    }
}

pub fn level_ru(level: u8) -> &'static str {
    match level {
        0 => "нет диплома",
        1 => "колледж",
        2 => "бакалавр",
        3 => "магистр",
        _ => "кандидат наук",
    }
}

pub fn study_line(s: &Study) -> String {
    format!("Studying: {} ({} months left).", s.program, s.months_left)
}
