#![recursion_limit = "1024"]
//! AI World core: a headless, deterministic simulation of human lives.
//! The core owns the physics (time, money, space, bodies, relationships). Language models only
//! decide what residents want; they never produce the numbers the world runs on.

pub mod agenda;
#[path = "social/aliases.rs"]
pub mod aliases;
pub mod assets;
pub mod bank;
pub mod beliefs;
pub mod business;
pub mod calendar;
pub mod casting;
pub mod city_catalog;
pub mod discovery;
pub mod dossier;
pub mod education;
pub mod events;
pub mod exchange;
pub mod news;
pub mod health;
pub mod history;
pub mod i18n;
pub mod identity;
pub mod initiatives;
pub mod initiative_runtime;
pub mod intent_planner;
pub mod judge;
pub mod law;
pub mod lab;
pub mod legal;
pub mod life;
pub mod llm;
pub mod market;
pub mod mind;
pub mod mock;
pub mod model;
pub mod pack;
pub mod pricing;
pub mod projects;
mod recall;
pub mod replay;
pub mod rng;
pub mod sim;
pub mod stats;
pub mod works;
pub mod social;
pub mod society;
pub mod store;
pub mod studio;
pub mod time;
pub mod world;
