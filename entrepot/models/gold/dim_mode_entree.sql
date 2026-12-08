-- Dimension mode d'entrée (type d'admission, table HL7 0007).

select * from (
    values
        ('E', 'Urgence',        true),
        ('U', 'Urgence',        true),
        ('R', 'Programmée',     false),
        ('L', 'Accouchement',   false)
) as m (mode_entree_code, mode_entree, est_non_programme)
