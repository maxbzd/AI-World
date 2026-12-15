use super::*;

#[test]
fn fills_only_the_absent_leaf_never_copies_sample() {
    let card =
        json!({"reply":"ok","person":{"portrait":{"headline":"Факт"},"name":"Тест","age":26}});
    let form = json!({"portrait":{"headline":"","biography":"NOT A DEFAULT"},"name":"","age":30});
    let paths = missing(&card, &form).unwrap();
    assert_eq!(paths, ["portrait.biography"]);
    for bad in [
        json!({"fill":{}}),
        json!({"fill":{"name":"подмена"}}),
        json!({"fill":{"portrait.biography":"bio","age":43}}),
        json!({"fill":{"portrait.biography":"bio"},"reply":"подмена"}),
        json!({"fill":{"portrait":{"biography":"bio"}}}),
    ] {
        assert!(apply(card.clone(), &paths, bad).is_err());
    }
    let result = apply(
        card.clone(),
        &paths,
        json!({"fill":{"portrait.biography":"Своя история"}}),
    )
    .unwrap();
    assert_eq!(result["person"]["portrait"]["biography"], "Своя история");
    assert_eq!(result["person"]["age"], 26);
    assert_eq!(result["person"]["portrait"]["headline"], "Факт");
    assert!(missing(&result, &form).is_none());
    assert!(apply(card, &["age".to_owned()], json!({"fill":{"age":27}})).is_err());
}

#[test]
fn never_repair_refusals_illegal_or_tiny_responses() {
    let form = json!({"portrait":{"headline":"","biography":""},"name":"","age":30});
    for value in [
        json!({"reply":"уточните","person":null}),
        json!({"reply":"ok","person":{"name":"Тест","age":28}}),
        json!({"reply":"ok","person":{"name":"Тест","age":"28","portrait":{}}}),
        json!({"reply":"ok","person":{"id":3,"name":"Тест","portrait":{}}}),
        json!({"reply":"ok","person":{"name":"Тест","portrait":{"memories":[]}}}),
        json!({"reply":"","person":{"name":"Тест","portrait":{}}}),
    ] {
        assert!(missing(&value, &form).is_none());
    }
    let mut big = form;
    for i in 0..=MAX_GAPS {
        big[format!("extra{i}")] = json!("");
    }
    assert!(
        missing(
            &json!({"reply":"ok","person":{"name":"Тест","portrait":{}}}),
            &big
        )
        .is_none()
    );
}
